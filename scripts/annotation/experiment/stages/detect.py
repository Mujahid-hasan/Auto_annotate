"""Detect stage: one detector call per tile, merged into frame coordinates.

``detect`` is the stage that turns an image into boxes. The detector client
(Task 2.2) speaks ``detect(image_path) -> list[Box]`` over one image, so the
stage owns the tiling: plan the windows with ``tile_windows``, let the
injected cropper produce each tile image, then map every tile-local box back
with ``tile_to_frame``. The mapping clamps to the frame, so a detection is
always inside the image bounds; a box that clamps away (zero area) is
dropped - it is not a box.

``conf`` is the arm's score floor: the detector service applies its own
threshold, but the arm's pre-registered confidence must be the one that
decides what enters the DAG, so a box below it is dropped here. The
default 0 keeps everything the service returns.

Merging is plain concatenation in tile order, then detector order:
overlaps between neighbouring tiles are expected and the ``nms`` stage
removes them. The cropper is injected (tests pass a fake that writes
nothing), and every box keeps the detector's class, score and sources.

The window plan actually used is the tiling provenance: when the context
carries a provenance sink, one ``tiles.jsonl`` row per frame records the
frame size, the tile size/overlap and every ``[x, y, w, h]`` window. The
``tile`` DAG entry is an explicit passthrough (a tile is not a Box), so
detect - the stage that plans and consumes the windows - is where the plan
is recorded.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from . import Box, Stage
from .tile import tile_to_frame, tile_windows

Rect = tuple[int, int, int, int]

# No extra filtering: the service's own threshold is the only one.
DEFAULT_CONF = 0.0


class Detector(Protocol):
    """The detector client this stage needs (Task 2.2)."""

    def detect(self, image_path: Path) -> list[Box]:
        """Detect boxes in one image, in that image's coordinates."""


class Cropper(Protocol):
    """Writes one tile of a frame and returns the image path to detect on."""

    def __call__(self, frame_path: Path, tile: Rect) -> Path: ...


def _checked_conf(conf: float) -> float:
    """The score floor, validated where it is bound."""
    if (isinstance(conf, bool) or not isinstance(conf, (int, float))
            or not 0.0 <= conf <= 1.0):
        raise ValueError(f"conf: expected a number in [0, 1], got {conf!r}")
    return float(conf)


def make_detect(detector: Detector, cropper: Cropper, *,
                tile_size: int, overlap: float,
                conf: float = DEFAULT_CONF) -> Stage:
    """Build the ``detect`` stage for a registry.

    ``tile_size``/``overlap`` come from the arm config; ``tile_windows``
    validates them on every frame. ``conf`` is the arm's score floor on the
    detector's boxes (see the module docstring). ``cropper`` is injected so
    the stage stays testable without touching the filesystem. The incoming
    boxes are ignored: detect is a source stage.
    """
    conf = _checked_conf(conf)

    def detect_stage(ctx, _boxes):
        found: list[Box] = []
        below_conf = 0
        windows = tile_windows(ctx.image_size, tile_size, overlap)
        if ctx.provenance is not None:
            ctx.provenance.record_tiles(
                image_size=ctx.image_size, tile_size=tile_size,
                overlap=overlap,
                windows=[(x0, y0, x1 - x0, y1 - y0)
                         for x0, y0, x1, y1 in windows])
        for tile in windows:
            tile_path = cropper(ctx.frame_path, tile)
            for box in detector.detect(tile_path):
                if box.score < conf:
                    below_conf += 1
                    continue  # the arm's pre-registered floor
                xyxy = tile_to_frame(box.xyxy, tile, ctx.image_size)
                if xyxy[2] <= xyxy[0] or xyxy[3] <= xyxy[1]:
                    continue  # clamped away: zero area is not a box
                found.append(Box(box.cls, xyxy, box.score, box.sources))
        ctx.stage_counts["detect"] = {"below_conf": below_conf}
        return found

    return detect_stage
