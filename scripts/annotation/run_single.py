#!/usr/bin/env python3
"""Run the whole stage pipeline for ONE image and record every stage's output.

Unlike ``run_arm`` this is a diagnostic runner, not a benchmark run: the image
is any picture on disk (no gold labels, no benchmark lock, no frame index).
It reuses the same machinery - ``ArmConfig``, the stage registry, the service
clients and ``run_arm.run_frame`` - and adds a per-stage trace around it.

Usage::

    python scripts/annotation/run_single.py --image path\\to\\picture.jpg
    python scripts/annotation/run_single.py --image picture.jpg \\
        --arm configs/experiments/a3_verify.json --out reports/single/try1

Outputs (one directory per run, refused if it already exists):

``stages.json``
    Every stage's intermediate output, in config order. Schema below.
``tiles.jsonl`` / ``verify_boxes.jsonl``
    The run-sidecar rows the stages recorded, in the documented format
    (``docs/experiments/run-sidecars.md``); written only when those stages
    ran.
``overlay.png``
    The source image (capped at ``MAX_OVERLAY_SIDE`` px on the long side)
    with the final boxes drawn, one colour per class.
``panels.png``
    One panel per stage: tile windows, raw detections, NMS survivors,
    verify survivors, find-all additions, final boxes.
``summary.md``
    Counts per stage, wall time and the config used.

stages.json schema (``SCHEMA_VERSION``)
---------------------------------------
Top level, exactly ``PAYLOAD_FIELDS``::

    {"schema": 1, "status": "ok" | "failed",
     "generated_at": "<ISO-8601 UTC>", "wall_s": <number>,
     "image": {"path", "name", "width", "height"},
     "arm": {"arm", "name", "seed", "config_path", "config_sha256"},
     "services": {<service name>: <endpoint label>},
     "stages": [<stage entry>, ...],
     "final_boxes": [<box record>, ...],
     "error": null | {"kind", "stage", "type", "message", "service",
                      "hint", "traceback"}}

A box record is the run store's fixed mapping:
``{"class", "box_xyxy", "score", "sources"}`` (``box_to_record``).
Every stage entry has ``stage``, ``service``, ``params``, ``elapsed_ms``,
``counts``, ``boxes_in``, ``boxes_out`` and ``error``; the stage-specific
keys are:

``tile``
    ``tile``: ``{image_size, tile_size, overlap, windows: [[x, y, w, h], ...]}``
    - the window plan detect actually used (empty if the arm never tiled).
``detect``
    ``detections``: one row per raw detector box, per tile:
    ``{tile_index, tile, class, score, box, sources, frame_box, kept}``
    (``box`` is tile-local, ``frame_box`` the mapped frame box, ``kept``
    whether it survived the arm's conf floor / clamp into ``boxes_out``).
``nms``
    ``kept``: the survivors; ``suppressed``: one row per suppressed box
    ``{class, score, box, suppressed_by, iou}`` (``suppressed_by`` is the
    survivor that failed it, ``null`` only if the stage's output cannot be
    attributed).
``tighten``
    ``boxes``: per input box ``{input, output, score, decision, reason,
    checker_reply, elapsed_ms}`` - ``reason`` is ``tightened`` or
    ``tighten_failed``; tighten never drops.
``verify``
    ``boxes``: per evaluated box ``{input, decision, reason, checker_reply}``
    from the verify provenance rows.
``find_all``
    ``candidates``: every client box ``{concept, class, score, box, sources,
    error}``; ``added``: the boxes the stage appended to the frame. The
    ``counts`` map carries ``below_min_score``, ``duplicates``, ``capped``,
    ``added``, ``invalid`` and ``find_all_error``.
``track``
    ``propagated``: the boxes carried from the previous frame (empty for a
    single-image run - there is no previous frame).
``fuse``
    ``final``: the same boxes as the top-level ``final_boxes``.

Exit codes: ``0`` ok; ``1`` a stage failed; ``2`` bad input or an
unreachable service (the message names the service and what to start).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from experiment.config import ArmConfig, StageConfig, apply_thresholds
from experiment.record import (
    SIDECARS, TILES_SIDECAR, VERIFY_SIDECAR, ProvenanceRecorder,
    write_canonical_json)
from experiment.services import ServiceError
from experiment.stages import Box, FrameContext
from experiment.stages.nms import DEFAULT_IOU as NMS_IOU
from experiment.stages.tile import tile_to_frame
from experiment.stats import SystemClock, iso_z
from vlm import iou
from run_arm import (
    DEFAULT_DETECTOR_URL, DEFAULT_SAM3_URL, StageFailed, _require_stages,
    build_services, box_to_record, load_arm_config, load_registry, run_frame)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARM = ROOT / "configs" / "experiments" / "a4_find_all.json"
DEFAULT_OUT_ROOT = ROOT / "reports" / "single"

SCHEMA_VERSION = 1
STATUSES = ("ok", "failed")

# The visual cap: a 15k-wide source frame is 250 MB in RGB, and the overlay is
# a sanity check, not a measurement artifact.
MAX_OVERLAY_SIDE = 4096
PANEL_WIDTH = 1200
MAX_PANEL_HEIGHT = 900

CLASS_COLORS = {
    "person": (220, 50, 47),
    "telehandler": (38, 139, 210),
    "mixer": (133, 153, 0),
}
DEFAULT_COLOR = (203, 75, 22)
MUTED = (140, 140, 140)
TILE_COLOR = (181, 137, 0)

# What to start when a stage's service cannot be reached. Keyed by the arm
# config's service name, the same names build_services wires.
SERVICE_HINTS = {
    "yolo11l": "start the detector: on 192.168.55.23 run "
               "~/detector-ours/start.sh (port 8092)",
    "sam3": "start SAM3: on 192.168.55.23 run ~/sam3-ours/start.sh "
            "(port 8091) and open a generation that holds the image",
    "vlm": "start the VLM: on 192.168.55.23 run "
           "GPUS=2,3 PORT=9013 MAXLEN=65536 bash "
           "~/auto-annotate/launch_vl_only.sh",
}

# --- Schema constants -------------------------------------------------------

PAYLOAD_FIELDS = (
    "schema", "status", "generated_at", "wall_s", "image", "arm", "services",
    "stages", "final_boxes", "error")
IMAGE_FIELDS = ("path", "name", "width", "height")
ARM_FIELDS = ("arm", "name", "seed", "config_path", "config_sha256")
STAGE_FIELDS = (
    "stage", "service", "params", "elapsed_ms", "counts", "boxes_in",
    "boxes_out", "error")
ERROR_FIELDS = (
    "kind", "stage", "type", "message", "service", "hint", "traceback")
ERROR_KINDS = ("stage_error", "service_unreachable")


# --- Small validation helpers (the run store owns the strict style) ---------

def _object(where: str, value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {value!r}")
    return value


def _text(where: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected a string, got {value!r}")
    return value


def _number(where: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    return value


def _integer(where: str, value: object, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where}: expected an integer, got {value!r}")
    if value < minimum:
        raise ValueError(f"{where}: expected >= {minimum}, got {value!r}")
    return value


def _list(where: str, value: object) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected a list, got {value!r}")
    return value


def _box(where: str, value: object) -> None:
    """One box record: the run store's fixed class/xyxy/score/sources map."""
    record = _object(where, value)
    _text(f"{where}.class", record.get("class"))
    xyxy = _list(f"{where}.box_xyxy", record.get("box_xyxy"))
    if len(xyxy) != 4:
        raise ValueError(
            f"{where}.box_xyxy: expected 4 numbers, got {len(xyxy)}")
    for axis, coordinate in enumerate(xyxy):
        _number(f"{where}.box_xyxy[{axis}]", coordinate)
    score = _number(f"{where}.score", record.get("score"))
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"{where}.score: expected [0, 1], got {score!r}")
    for index, source in enumerate(_list(f"{where}.sources",
                                        record.get("sources"))):
        _text(f"{where}.sources[{index}]", source)


def _require(where: str, entry: dict, fields: tuple[str, ...]) -> None:
    missing = [field for field in fields if field not in entry]
    if missing:
        raise ValueError(f"{where}: missing required field {missing[0]!r}")


def validate_stages_payload(payload: dict) -> dict:
    """Validate one stages.json payload against the documented contract.

    Strict on the common shape (the fields every consumer may rely on) and on
    the stage-specific sections of stages that ran without error. Stage
    entries may carry additional keys - they are the stage detail - so an
    unknown key is not an error here, unlike the run store's artifacts.
    """
    _object("stages.json", payload)
    for field in PAYLOAD_FIELDS:
        if field not in payload:
            raise ValueError(f"stages.json: missing required field {field!r}")
    _integer("stages.json.schema", payload["schema"], minimum=1)
    status = _text("stages.json.status", payload["status"])
    if status not in STATUSES:
        raise ValueError(
            f"stages.json.status: expected one of {', '.join(STATUSES)}, "
            f"got {status!r}")
    _text("stages.json.generated_at", payload["generated_at"])
    _number("stages.json.wall_s", payload["wall_s"])
    if payload["wall_s"] < 0:
        raise ValueError("stages.json.wall_s: expected >= 0")

    image = _object("stages.json.image", payload["image"])
    _require("stages.json.image", image, IMAGE_FIELDS)
    _text("stages.json.image.path", image["path"])
    _text("stages.json.image.name", image["name"])
    _integer("stages.json.image.width", image["width"], minimum=1)
    _integer("stages.json.image.height", image["height"], minimum=1)

    arm = _object("stages.json.arm", payload["arm"])
    _require("stages.json.arm", arm, ARM_FIELDS)
    for field in ("arm", "name", "config_path", "config_sha256"):
        _text(f"stages.json.arm.{field}", arm[field])
    _integer("stages.json.arm.seed", arm["seed"])

    services = _object("stages.json.services", payload["services"])
    for name, label in services.items():
        _text(f"stages.json.services.{name}", label)

    for index, entry in enumerate(
            _list("stages.json.stages", payload["stages"])):
        _validate_stage_entry(f"stages.json.stages[{index}]", entry)
    for index, box in enumerate(
            _list("stages.json.final_boxes", payload["final_boxes"])):
        _box(f"stages.json.final_boxes[{index}]", box)

    error = payload["error"]
    if error is not None:
        _validate_error("stages.json.error", error)
    if status == "failed" and error is None:
        raise ValueError("stages.json: a failed run must carry an error")
    if status == "ok" and error is not None:
        raise ValueError("stages.json: an ok run must not carry an error")
    return payload


def _validate_error(where: str, error: object) -> None:
    record = _object(where, error)
    _require(where, record, ERROR_FIELDS)
    kind = _text(f"{where}.kind", record["kind"])
    if kind not in ERROR_KINDS:
        raise ValueError(
            f"{where}.kind: expected one of {', '.join(ERROR_KINDS)}, "
            f"got {kind!r}")
    if record["stage"] is not None:
        _text(f"{where}.stage", record["stage"])
    for field in ("type", "message", "traceback"):
        _text(f"{where}.{field}", record[field])
    if record["service"] is not None:
        _text(f"{where}.service", record["service"])
    if record["hint"] is not None:
        _text(f"{where}.hint", record["hint"])


def _validate_stage_entry(where: str, entry: object) -> None:
    record = _object(where, entry)
    _require(where, record, STAGE_FIELDS)
    stage = record["stage"]
    if stage is not None:
        _text(f"{where}.stage", stage)
    if record["service"] is not None:
        _text(f"{where}.service", record["service"])
    _object(f"{where}.params", record["params"])
    if record["elapsed_ms"] is not None:
        _number(f"{where}.elapsed_ms", record["elapsed_ms"])
    counts = _object(f"{where}.counts", record["counts"])
    for name, value in counts.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(
                f"{where}.counts.{name}: expected a number, got {value!r}")
    for field in ("boxes_in", "boxes_out"):
        for index, box in enumerate(_list(f"{where}.{field}", record[field])):
            _box(f"{where}.{field}[{index}]", box)
    if record["error"] is not None:
        _validate_error(f"{where}.error", record["error"])
        return  # a failed stage records no detail section
    if stage == "tile":
        tile = _object(f"{where}.tile", record.get("tile"))
        _require(f"{where}.tile", tile,
                 ("image_size", "tile_size", "overlap", "windows"))
    elif stage == "detect":
        _list(f"{where}.detections", record.get("detections"))
    elif stage == "nms":
        _list(f"{where}.kept", record.get("kept"))
        _list(f"{where}.suppressed", record.get("suppressed"))
    elif stage in ("tighten", "verify"):
        _list(f"{where}.boxes", record.get("boxes"))
    elif stage == "find_all":
        _list(f"{where}.candidates", record.get("candidates"))
        _list(f"{where}.added", record.get("added"))
    elif stage == "track":
        _list(f"{where}.propagated", record.get("propagated"))


# --- Recording sinks --------------------------------------------------------

class _MemoryProvenance(ProvenanceRecorder):
    """The run provenance sidecars plus an in-memory copy of every row.

    The stages record through the frame context exactly as in a run_arm run,
    so ``tiles.jsonl`` / ``verify_boxes.jsonl`` land in the output directory
    in the documented format; the copy is what the stage trace is assembled
    from (the observer runs before the frame's rows are flushed).
    """

    def __init__(self, out_dir: Path):
        super().__init__(out_dir)
        self.rows = {name: [] for name in SIDECARS}

    def record_verify(self, **kwargs) -> None:
        super().record_verify(**kwargs)
        self.rows[VERIFY_SIDECAR].append(self._rows[VERIFY_SIDECAR][-1])

    def record_tiles(self, **kwargs) -> None:
        super().record_tiles(**kwargs)
        self.rows[TILES_SIDECAR].append(self._rows[TILES_SIDECAR][-1])


class _TileLog:
    """The tile windows detect asks the cropper for, in plan order.

    The cropper is called once per planned window, immediately before that
    tile's detector call, so ``index`` at detect time is the tile the raw
    detections belong to - no tiling logic is repeated here.
    """

    def __init__(self):
        self.windows: list[list[int]] = []
        self.index = -1

    def wrap(self, cropper):
        def recording_cropper(frame_path, tile):
            self.index += 1
            self.windows.append([int(value) for value in tile])
            return cropper(frame_path, tile)
        return recording_cropper


class _DetectorTrace:
    """Records the detector's raw reply for every tile call."""

    def __init__(self, inner, tiles: _TileLog):
        self.inner = inner
        self.tiles = tiles
        self.calls: list[dict] = []

    def detect(self, image_path):
        call = {
            "tile_index": self.tiles.index,
            "tile": list(self.tiles.windows[-1]) if self.tiles.windows else None,
            "boxes": [],
            "error": None,
        }
        try:
            boxes = self.inner.detect(image_path)
        except Exception as exc:
            call["error"] = f"{type(exc).__name__}: {exc}"
            raise
        else:
            call["boxes"] = [box_to_record(box) for box in boxes]
            return boxes
        finally:
            self.calls.append(call)


class _Sam3Trace:
    """Records every SAM3 call the tighten / find_all stages make."""

    def __init__(self, inner):
        self.inner = inner
        self.tighten_calls: list[dict] = []
        self.find_all_calls: list[dict] = []

    def tighten(self, image_path, box, cls):
        call = {"input": box_to_record(box), "reply": None, "error": None,
                "elapsed_ms": 0.0}
        started = time.perf_counter()
        try:
            result = self.inner.tighten(image_path, box, cls)
        except Exception as exc:
            call["error"] = f"{type(exc).__name__}: {exc}"
            raise
        else:
            call["reply"] = box_to_record(result)
            return result
        finally:
            call["elapsed_ms"] = round(
                (time.perf_counter() - started) * 1000.0, 3)
            self.tighten_calls.append(call)

    def find_all(self, image_path, concept, min_score=0.0):
        call = {"concept": concept, "boxes": [], "error": None,
                "elapsed_ms": 0.0}
        started = time.perf_counter()
        try:
            found = self.inner.find_all(image_path, concept, min_score)
        except Exception as exc:
            call["error"] = f"{type(exc).__name__}: {exc}"
            raise
        else:
            call["boxes"] = [box_to_record(box) for box in found]
            return found
        finally:
            call["elapsed_ms"] = round(
                (time.perf_counter() - started) * 1000.0, 3)
            self.find_all_calls.append(call)


class _VlmTrace:
    """Records every feature-question call and its parsed answers."""

    def __init__(self, inner):
        self.inner = inner
        self.calls: list[dict] = []

    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        call = {"keys": list(keys), "text_keys": list(text_keys),
                "answers": None, "error": None, "elapsed_ms": 0.0}
        started = time.perf_counter()
        try:
            answers = self.inner.verify_b64(
                image_b64, prompt, keys, text_keys=text_keys)
        except Exception as exc:
            call["error"] = f"{type(exc).__name__}: {exc}"
            raise
        else:
            call["answers"] = dict(answers)
            return answers
        finally:
            call["elapsed_ms"] = round(
                (time.perf_counter() - started) * 1000.0, 3)
            self.calls.append(call)


class _Traces:
    """The recorders one run feeds; filled by :func:`_wrap_services`."""

    def __init__(self):
        self.tiles = _TileLog()
        self.detector: _DetectorTrace | None = None
        self.sam3: _Sam3Trace | None = None
        self.vlm: _VlmTrace | None = None


def _wrap_services(services: dict, traces: _Traces) -> dict:
    """Wrap the clients the stages call, keeping every other entry as is.

    The wrappers are transparent (they return exactly what the client
    returned and re-raise exactly what it raised); they only record. Names
    are the arm config's service names, the same ones ``build_services``
    wires.
    """
    wrapped = dict(services)
    if "cropper" in wrapped:
        wrapped["cropper"] = traces.tiles.wrap(wrapped["cropper"])
    for name, client in services.items():
        if name == "yolo11l":
            traces.detector = _DetectorTrace(client, traces.tiles)
            wrapped[name] = traces.detector
        elif name == "sam3":
            traces.sam3 = _Sam3Trace(client)
            wrapped[name] = traces.sam3
        elif name == "vlm":
            traces.vlm = _VlmTrace(client)
            wrapped[name] = traces.vlm
    return wrapped


# --- Stage detail -----------------------------------------------------------

def _stage_entry(stage: StageConfig, boxes_in: list[Box],
                 boxes_out: list[Box], counts: dict,
                 elapsed_ms: float) -> dict:
    return {
        "stage": stage.stage,
        "service": stage.service,
        "params": dict(stage.params),
        "elapsed_ms": elapsed_ms,
        "counts": dict(counts),
        "boxes_in": [box_to_record(box) for box in boxes_in],
        "boxes_out": [box_to_record(box) for box in boxes_out],
        "error": None,
    }


def _detect_rows(trace: _DetectorTrace | None, boxes_out: list[Box],
                 image_size: tuple[int, int]) -> list[dict]:
    """Every raw detector box, per tile, with its frame mapping and fate."""
    if trace is None:
        return []
    consumed = [False] * len(boxes_out)
    rows: list[dict] = []
    for call in trace.calls:
        tile = call["tile"]
        for box in call["boxes"]:
            row = {
                "tile_index": call["tile_index"],
                "tile": tile,
                "class": box["class"],
                "score": box["score"],
                "box": box["box_xyxy"],
                "sources": box["sources"],
                "frame_box": None,
                "kept": False,
            }
            if tile is not None:
                frame_box = tile_to_frame(
                    tuple(box["box_xyxy"]), tuple(tile), image_size)
                row["frame_box"] = list(frame_box)
                for index, out in enumerate(boxes_out):
                    if (not consumed[index] and out.cls == box["class"]
                            and out.score == box["score"]
                            and tuple(out.xyxy) == tuple(frame_box)):
                        consumed[index] = True
                        row["kept"] = True
                        break
            rows.append(row)
    return rows


def _suppressed_rows(boxes_in: list[Box], boxes_out: list[Box],
                     threshold: float) -> list[dict]:
    """Attribute every NMS-suppressed box to the survivor that failed it.

    The kept list preserves greedy order per class, so the first survivor of
    the same class with IoU >= threshold is exactly the box whose
    ``all(iou < threshold)`` failed when the suppressed box was considered -
    the same rule the stage runs, read back from its output.
    """
    kept_ids = {id(box) for box in boxes_out}
    rows: list[dict] = []
    for box in boxes_in:
        if id(box) in kept_ids or any(box == other for other in boxes_out):
            continue
        suppressor = next(
            (kept for kept in boxes_out
             if kept.cls == box.cls
             and iou(kept.xyxy, box.xyxy) >= threshold), None)
        rows.append({
            "class": box.cls,
            "score": box.score,
            "box": list(box.xyxy),
            "suppressed_by": (None if suppressor is None
                              else box_to_record(suppressor)),
            "iou": (None if suppressor is None
                    else round(iou(box.xyxy, suppressor.xyxy), 6)),
        })
    return rows


def _tighten_rows(boxes_in: list[Box], boxes_out: list[Box],
                  trace: _Sam3Trace | None) -> list[dict]:
    """Per input box: the refined box or the failure, from the client trace."""
    calls = trace.tighten_calls if trace is not None else []
    rows: list[dict] = []
    for index, box in enumerate(boxes_in):
        call = calls[index] if index < len(calls) else None
        out = boxes_out[index] if index < len(boxes_out) else None
        failed = call is not None and call["error"] is not None
        rows.append({
            "input": box_to_record(box),
            "output": None if out is None else box_to_record(out),
            "score": box.score,
            "decision": "kept",  # tighten never drops a box
            "reason": "tighten_failed" if failed else "tightened",
            "checker_reply": (None if call is None
                              else call["reply"] or call["error"]),
            "elapsed_ms": None if call is None else call["elapsed_ms"],
        })
    return rows


def _verify_rows(provenance: _MemoryProvenance) -> list[dict]:
    """Per evaluated box: the verify sidecar rows as trace entries."""
    return [{
        "input": {"class": row["class"], "box_xyxy": row["box_xyxy"],
                  "score": row["score"]},
        "score": row["score"],
        "decision": row["decision"],
        "reason": row["reason"],
        "checker_reply": row["reply"],
    } for row in provenance.rows[VERIFY_SIDECAR]]


def _find_all_rows(boxes_in: list[Box], boxes_out: list[Box],
                   stage: StageConfig, trace: _Sam3Trace | None
                   ) -> tuple[list[dict], list[dict]]:
    """All client candidates and the boxes the stage appended.

    ``find_all`` returns ``[*boxes, *accepted]`` (its documented contract), so
    the tail past the input length is exactly what it added.
    """
    concepts = stage.params.get("concepts")
    concept_class = concepts if isinstance(concepts, dict) else {}
    calls = trace.find_all_calls if trace is not None else []
    candidates = [{
        "concept": call["concept"],
        "class": concept_class.get(call["concept"]),
        "score": box["score"],
        "box": box["box_xyxy"],
        "sources": box["sources"],
        "error": call["error"],
    } for call in calls for box in call["boxes"]]
    added = [box_to_record(box) for box in boxes_out[len(boxes_in):]]
    return candidates, added


def _enrich(entry: dict, stage: StageConfig, boxes_in: list[Box],
            boxes_out: list[Box], traces: _Traces,
            provenance: _MemoryProvenance,
            image_size: tuple[int, int]) -> None:
    """Attach the stage-specific detail section to one stage entry."""
    name = stage.stage
    if name == "detect":
        entry["detections"] = _detect_rows(
            traces.detector, boxes_out, image_size)
    elif name == "nms":
        entry["kept"] = [box_to_record(box) for box in boxes_out]
        entry["suppressed"] = _suppressed_rows(
            boxes_in, boxes_out, stage.params.get("iou", NMS_IOU))
    elif name == "tighten":
        entry["boxes"] = _tighten_rows(boxes_in, boxes_out, traces.sam3)
    elif name == "verify":
        entry["boxes"] = _verify_rows(provenance)
    elif name == "find_all":
        entry["candidates"], entry["added"] = _find_all_rows(
            boxes_in, boxes_out, stage, traces.sam3)
    elif name == "track":
        entry["propagated"] = [
            box_to_record(box) for box in boxes_out[len(boxes_in):]]
    elif name == "fuse":
        entry["final"] = [box_to_record(box) for box in boxes_out]


def _fill_tile(entries: list[dict], provenance: _MemoryProvenance,
               image_size: tuple[int, int]) -> None:
    """Fill the tile entry from the plan detect recorded (it runs later)."""
    entry = next((item for item in entries if item["stage"] == "tile"), None)
    if entry is None or entry.get("error") is not None:
        return
    rows = provenance.rows[TILES_SIDECAR]
    if rows:
        row = rows[-1]
        entry["tile"] = {
            "image_size": row["image_size"],
            "tile_size": row["tile_size"],
            "overlap": row["overlap"],
            "windows": row["windows"],
        }
    else:
        entry["tile"] = {
            "image_size": list(image_size),
            "tile_size": None,
            "overlap": None,
            "windows": [],
        }


# --- Errors -----------------------------------------------------------------

def _cause_chain(exc: BaseException) -> list[BaseException]:
    """The exception and its causes/contexts, nearest first, cycle-safe."""
    chain: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


def _error_payload(exc: BaseException, stage: str | None,
                   config: ArmConfig) -> dict:
    """One error record; an unreachable service also gets a start hint."""
    stage_config = next(
        (item for item in config.stages if item.stage == stage), None)
    service = stage_config.service if stage_config is not None else None
    chain = _cause_chain(exc)
    service_error = next(
        (item for item in chain if isinstance(item, ServiceError)), None)
    kind = "service_unreachable" if service_error is not None else "stage_error"
    cause = exc.__cause__ or exc
    hint = None
    if kind == "service_unreachable":
        hint = SERVICE_HINTS.get(service)
        if hint is None:
            hint = ("check that the service named by the stage is running "
                    "and reachable")
    return {
        "kind": kind,
        "stage": stage,
        "type": type(cause).__name__,
        "message": str(cause),
        "service": service,
        "hint": hint,
        "traceback": "".join(traceback.format_exception(exc)),
    }


# --- Visuals ----------------------------------------------------------------

def _font(size: int):
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow: no sized default font
        return ImageFont.load_default()


def _load_scaled(path: Path, max_side: int):
    """(RGB image capped at max_side, original (width, height)).

    JPEG sources are drafted down while decoding (PIL's ``draft``), so a
    15k-wide frame never sits in memory at full resolution just to be
    downscaled.
    """
    from PIL import Image

    with Image.open(path) as raw:
        original = raw.size
        if max(original) > max_side:
            raw.draft("RGB", (max_side, max_side))
        image = raw.convert("RGB")
    if max(image.size) > max_side:
        image.thumbnail((max_side, max_side), Image.LANCZOS)
    return image, original


def _color(cls: str) -> tuple[int, int, int]:
    return CLASS_COLORS.get(cls, DEFAULT_COLOR)


def _draw_box(draw, box: dict, scale: float, width: int,
              color: tuple[int, int, int] | None = None,
              label: bool = True, font=None) -> None:
    x1, y1, x2, y2 = (value * scale for value in box["box_xyxy"])
    stroke = color or _color(box["class"])
    draw.rectangle([x1, y1, x2, y2], outline=stroke, width=width)
    if not label:
        return
    text = f'{box["class"]} {box["score"]:.2f}'
    if font is None:
        draw.text((x1 + 2, y1 + 1), text, fill=stroke)
        return
    left, top, right, bottom = draw.textbbox((x1 + 2, y1 + 1), text, font=font)
    draw.rectangle([left - 1, top - 1, right + 1, bottom + 1], fill=stroke)
    draw.text((x1 + 2, y1 + 1), text, fill=(255, 255, 255), font=font)


def _write_overlay(image_path: Path, boxes: list[dict], path: Path) -> None:
    """The source image with the final boxes drawn, capped for size."""
    from PIL import ImageDraw

    image, original = _load_scaled(image_path, MAX_OVERLAY_SIDE)
    scale = image.width / original[0]
    draw = ImageDraw.Draw(image)
    width = max(2, round(min(image.size) / 300))
    font = _font(max(12, round(min(image.size) / 80)))
    for box in boxes:
        _draw_box(draw, box, scale, width, font=font)
    if not boxes:
        draw.text((8, 8), "no boxes after the pipeline", fill=(200, 0, 0),
                  font=_font(20))
    image.save(path, format="PNG")


def _panel_title(entry: dict) -> str:
    counts = entry.get("counts") or {}
    name = entry["stage"]
    if entry.get("error") is not None:
        return f"{name}: FAILED - {entry['error']['message'][:100]}"
    detail = ""
    if name == "tile":
        tile = entry.get("tile") or {}
        detail = (f" - {len(tile.get('windows', []))} windows "
                  f"{tile.get('tile_size')} px @ {tile.get('overlap')}")
    elif name == "detect":
        detections = entry.get("detections", [])
        kept = sum(1 for row in detections if row["kept"])
        detail = (f" - {len(detections)} raw detections, {kept} kept "
                  f"(below_conf {counts.get('below_conf', 0)})")
    elif name == "nms":
        detail = (f" - {len(entry.get('kept', []))} kept, "
                  f"{len(entry.get('suppressed', []))} suppressed")
    elif name == "find_all":
        detail = (f" - {len(entry.get('candidates', []))} candidates, "
                  f"{len(entry.get('added', []))} added")
    else:
        detail = f" - {counts.get('in', 0)} -> {counts.get('out', 0)} boxes"
    return f"{name}{detail}"


def _draw_panel_stage(draw, entry: dict, scale: float, font) -> None:
    name = entry["stage"]
    if name == "tile":
        for window in (entry.get("tile") or {}).get("windows", []):
            x, y, w, h = window
            draw.rectangle(
                [x * scale, y * scale, (x + w) * scale, (y + h) * scale],
                outline=TILE_COLOR, width=1)
    elif name == "detect":
        for row in entry.get("detections", []):
            if row["frame_box"] is None:
                continue
            box = {"class": row["class"], "score": row["score"],
                   "box_xyxy": row["frame_box"]}
            _draw_box(draw, box, scale, 2 if row["kept"] else 1,
                      color=None if row["kept"] else MUTED,
                      label=row["kept"], font=font)
    elif name == "nms":
        for row in entry.get("suppressed", []):
            box = {"class": row["class"], "score": row["score"],
                   "box_xyxy": row["box"]}
            _draw_box(draw, box, scale, 1, color=MUTED, label=False)
        for box in entry.get("kept", []):
            _draw_box(draw, box, scale, 2, label=False)
    else:
        for box in entry.get("boxes_out", []):
            _draw_box(draw, box, scale, 2, label=False)


def _write_panels(image_path: Path, entries: list[dict], path: Path) -> None:
    """One labelled panel per stage, stacked top to bottom."""
    from PIL import Image, ImageDraw

    source, original = _load_scaled(
        image_path, max(PANEL_WIDTH, MAX_PANEL_HEIGHT))
    scale = min(PANEL_WIDTH / original[0], MAX_PANEL_HEIGHT / original[1], 1.0)
    panel_size = (max(1, round(original[0] * scale)),
                  max(1, round(original[1] * scale)))
    base = source if source.size == panel_size else source.resize(
        panel_size, Image.LANCZOS)
    font = _font(14)
    bar = 24
    panels = []
    for entry in entries:
        frame = base.copy()
        draw = ImageDraw.Draw(frame)
        _draw_panel_stage(draw, entry, scale, font)
        canvas = Image.new(
            "RGB", (frame.width, frame.height + bar), (18, 18, 18))
        canvas.paste(frame, (0, bar))
        ImageDraw.Draw(canvas).text(
            (6, 4), _panel_title(entry), fill=(240, 240, 240), font=font)
        panels.append(canvas)
    if not panels:
        panels = [Image.new("RGB", (panel_size[0], bar), (18, 18, 18))]
    total = sum(panel.height for panel in panels) + 4 * (len(panels) - 1)
    out = Image.new("RGB", (max(panel.width for panel in panels), total),
                    (0, 0, 0))
    y = 0
    for panel in panels:
        out.paste(panel, (0, y))
        y += panel.height + 4
    out.save(path, format="PNG")


# --- Summary ----------------------------------------------------------------

def _detail_line(entry: dict) -> str:
    name = entry["stage"]
    counts = entry.get("counts") or {}
    if entry.get("error") is not None:
        return entry["error"]["message"].replace("|", "/")[:120]
    if name == "tile":
        tile = entry.get("tile") or {}
        return (f"{len(tile.get('windows', []))} windows, tile "
                f"{tile.get('tile_size')}, overlap {tile.get('overlap')}")
    if name == "detect":
        return (f"{len(entry.get('detections', []))} raw detections, "
                f"below_conf {counts.get('below_conf', 0)}")
    if name == "nms":
        return (f"{len(entry.get('kept', []))} kept, "
                f"{len(entry.get('suppressed', []))} suppressed")
    if name == "verify":
        rows = entry.get("boxes", [])
        dropped = sum(1 for row in rows if row["decision"] == "dropped")
        return f"{len(rows)} evaluated, {dropped} dropped"
    if name == "find_all":
        return (f"{len(entry.get('candidates', []))} candidates, "
                f"{counts.get('below_min_score', 0)} below min_score, "
                f"{counts.get('duplicates', 0)} duplicates, "
                f"{counts.get('capped', 0)} capped, "
                f"{counts.get('added', 0)} added")
    if name == "tighten":
        rows = entry.get("boxes", [])
        failed = sum(1 for row in rows if row["reason"] == "tighten_failed")
        return f"{len(rows)} boxes, {failed} failed"
    if name == "track":
        return (f"matched {counts.get('matched', 0)}, propagated "
                f"{counts.get('propagated', 0)}, unanchored "
                f"{counts.get('unanchored', 0)}")
    if name == "fuse":
        return (f"rule_dropped {counts.get('rule_dropped', 0)}, merged "
                f"{counts.get('merged', 0)}")
    return ", ".join(f"{key} {value}" for key, value in counts.items())


def _write_summary(path: Path, payload: dict) -> None:
    image = payload["image"]
    arm = payload["arm"]
    lines = [
        f"# Single-image run: {image['name']}",
        "",
        f"- Status: **{payload['status']}**",
        f"- Arm: {arm['arm']} ({arm['name']}), seed {arm['seed']}",
        f"- Config: {arm['config_path']} (sha256 {arm['config_sha256']})",
        f"- Image: {image['path']} ({image['width']}x{image['height']})",
        f"- Wall time: {payload['wall_s']:.3f} s",
        f"- Generated: {payload['generated_at']}",
    ]
    if payload["error"] is not None:
        error = payload["error"]
        lines.append(
            f"- Failed at stage: {error['stage']} - {error['message']}")
        if error["hint"]:
            lines.append(f"- Hint: {error['hint']}")
    lines += [
        "",
        "## Stages",
        "",
        "| stage | in | out | detail | ms |",
        "|---|---|---|---|---|",
    ]
    for entry in payload["stages"]:
        counts = entry.get("counts") or {}
        milliseconds = entry.get("elapsed_ms")
        lines.append(
            f"| {entry['stage']} | {counts.get('in', '-')} | "
            f"{counts.get('out', '-')} | {_detail_line(entry)} | "
            f"{'-' if milliseconds is None else f'{milliseconds:.1f}'} |")
    lines += ["", f"## Final boxes ({len(payload['final_boxes'])})", ""]
    for box in payload["final_boxes"]:
        xyxy = ", ".join(f"{value:.1f}" for value in box["box_xyxy"])
        lines.append(
            f"- {box['class']} {box['score']:.3f} [{xyxy}] "
            f"sources={','.join(box['sources']) or '-'}")
    if not payload["final_boxes"]:
        lines.append("_No boxes survived the pipeline._")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- The runner -------------------------------------------------------------

def _image_size(path: Path) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as image:
        return image.size


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def run_single(image, *, arm_path=DEFAULT_ARM, out=None, variant=None,
               registry=None, services=None, service_labels=None,
               clock=None, size_probe=None,
               detector_url=DEFAULT_DETECTOR_URL,
               sam3_url=DEFAULT_SAM3_URL):
    """Run the arm's whole stage DAG on one image and write its trace.

    Everything external is injectable, like ``run_arm``: ``registry`` and
    ``services`` replace the real ones, ``clock``/``size_probe`` the time and
    image-size sources. The return value is a ``SingleResult``; the artifacts
    are in ``result.out_dir``.
    """
    image_path = Path(image)
    if not image_path.is_file():
        raise ValueError(f"image: not a file: {image_path}")
    width, height = (size_probe or _image_size)(image_path)
    if width <= 0 or height <= 0:
        raise ValueError(
            f"image: expected a non-empty picture, got {width}x{height}")

    config, config_sha256 = load_arm_config(arm_path)
    if variant is not None:
        config = apply_thresholds(config, variant)

    clock = SystemClock() if clock is None else clock
    out_dir = (Path(out) if out is not None
               else DEFAULT_OUT_ROOT / _stamp(clock.wall()))
    if out_dir.exists():
        raise ValueError(
            f"out: {out_dir} already exists; a single-image run never "
            "overwrites an earlier one")
    out_dir.mkdir(parents=True)

    if services is None:
        services, labels = build_services(
            config, detector_url=detector_url, sam3_url=sam3_url)
    else:
        labels = dict(service_labels or {})
    provenance = _MemoryProvenance(out_dir)
    traces = _Traces()
    services = _wrap_services(services, traces)
    registry = load_registry(registry, config=config, services=services)
    _require_stages(config, registry)

    entries: list[dict] = []
    final_boxes: list[Box] = []
    error: dict | None = None
    image_size = (width, height)
    started = clock.monotonic()

    def observe(name, boxes_in, boxes_out, counts, elapsed_ms):
        nonlocal final_boxes
        stage = next(item for item in config.stages if item.stage == name)
        entry = _stage_entry(stage, boxes_in, boxes_out, counts, elapsed_ms)
        _enrich(entry, stage, boxes_in, boxes_out, traces, provenance,
                image_size)
        entries.append(entry)
        final_boxes = list(boxes_out)

    provenance.begin_frame(image_path.name)
    try:
        final_boxes, _timing, _counts = run_frame(
            FrameContext(image_path, image_size, config.arm, config.seed,
                         services, provenance=provenance),
            config.stages, registry, clock, on_result=observe)
    except StageFailed as exc:
        error = _error_payload(exc, exc.stage, config)
        stage = next(
            (item for item in config.stages if item.stage == exc.stage), None)
        entries.append({
            "stage": exc.stage,
            "service": None if stage is None else stage.service,
            "params": {} if stage is None else dict(stage.params),
            "elapsed_ms": None,
            "counts": {},
            "boxes_in": [],
            "boxes_out": [],
            "error": error,
        })
    except Exception as exc:  # a bug outside a stage: still leave a trace
        error = _error_payload(exc, None, config)
        entries.append({
            "stage": None,
            "service": None,
            "params": {},
            "elapsed_ms": None,
            "counts": {},
            "boxes_in": [],
            "boxes_out": [],
            "error": error,
        })
    finally:
        provenance.flush_frame()

    wall_s = max(clock.monotonic() - started, 0.0)
    _fill_tile(entries, provenance, image_size)
    status = "ok" if error is None else "failed"
    final_records = [box_to_record(box) for box in final_boxes]
    payload = {
        "schema": SCHEMA_VERSION,
        "status": status,
        "generated_at": iso_z(clock.wall()),
        "wall_s": round(wall_s, 3),
        "image": {
            "path": str(image_path.resolve()),
            "name": image_path.name,
            "width": width,
            "height": height,
        },
        "arm": {
            "arm": config.arm,
            "name": config.name,
            "seed": config.seed,
            "config_path": str(Path(arm_path)),
            "config_sha256": config_sha256,
        },
        "services": dict(labels),
        "stages": entries,
        "final_boxes": final_records,
        "error": error,
    }
    validate_stages_payload(payload)
    write_canonical_json(out_dir / "stages.json", payload)
    _write_overlay(image_path, final_records, out_dir / "overlay.png")
    _write_panels(image_path, entries, out_dir / "panels.png")
    _write_summary(out_dir / "summary.md", payload)

    return SingleResult(
        out_dir=out_dir,
        status=status,
        exit_code=0 if error is None else (
            2 if error["kind"] == "service_unreachable" else 1),
        stages_total=len(config.stages),
        stages_done=sum(1 for entry in entries
                        if entry["stage"] is not None
                        and entry["error"] is None),
        final_boxes=len(final_records),
        error=error,
    )


class SingleResult:
    """What one single-image run recorded."""

    def __init__(self, *, out_dir: Path, status: str, exit_code: int,
                 stages_total: int, stages_done: int, final_boxes: int,
                 error: dict | None):
        self.out_dir = out_dir
        self.status = status
        self.exit_code = exit_code
        self.stages_total = stages_total
        self.stages_done = stages_done
        self.final_boxes = final_boxes
        self.error = error


# --- CLI ---------------------------------------------------------------------

def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--image", required=True,
        help="any image on disk; no gold labels are needed")
    parser.add_argument(
        "--arm", default=str(DEFAULT_ARM),
        help="arm config JSON file (default: %(default)s)")
    parser.add_argument(
        "--out",
        help="output directory (default: reports/single/<UTC stamp>)")
    parser.add_argument(
        "--variant",
        help="pre-declared threshold variant of the arm config to apply")
    parser.add_argument(
        "--detector-url", default=DEFAULT_DETECTOR_URL,
        help="YOLO11l detector base URL (default: %(default)s)")
    parser.add_argument(
        "--sam3-url", default=DEFAULT_SAM3_URL,
        help="SAM3 base URL (default: %(default)s)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Thin CLI: parse, run, print the outcome and any service hint."""
    args = _parse_args(argv)
    try:
        result = run_single(
            args.image, arm_path=args.arm, out=args.out,
            variant=args.variant, detector_url=args.detector_url,
            sam3_url=args.sam3_url)
    except (ValueError, OSError) as exc:
        print(f"run_single: {exc}", file=sys.stderr)
        return 2
    print(f"single run {result.out_dir}: {result.status} "
          f"({result.stages_done}/{result.stages_total} stages, "
          f"{result.final_boxes} final boxes)")
    if result.error is not None:
        error = result.error
        where = f"stage {error['stage']!r}: " if error["stage"] else ""
        print(f"run_single: {where}{error['message']}", file=sys.stderr)
        if error["hint"]:
            print(f"run_single: hint: {error['hint']}", file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
