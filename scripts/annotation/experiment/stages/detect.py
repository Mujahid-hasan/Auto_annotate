"""Detect stage: one detector call per tile, merged into frame coordinates.

``detect`` is the stage that turns an image into boxes. The detector client
(Task 2.2) speaks ``detect(image_path) -> list[Box]`` over one image, so the
stage owns the tiling: plan the windows with ``tile_windows``, let the
injected cropper produce each tile image, then map every tile-local box back
with ``tile_to_frame``. The mapping clamps to the frame, so a detection is
always inside the image bounds; a box that clamps away (zero area) is
dropped - it is not a box.

Merging is plain concatenation in tile order, then detector order:
overlaps between neighbouring tiles are expected and the ``nms`` stage
removes them. The cropper is injected (tests pass a fake that writes
nothing), and every box keeps the detector's class, score and sources.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from . import Box, Stage
from .tile import tile_to_frame, tile_windows

Rect = tuple[int, int, int, int]


class Detector(Protocol):
    """The detector client this stage needs (Task 2.2)."""

    def detect(self, image_path: Path) -> list[Box]:
        """Detect boxes in one image, in that image's coordinates."""


class Cropper(Protocol):
    """Writes one tile of a frame and returns the image path to detect on."""

    def __call__(self, frame_path: Path, tile: Rect) -> Path: ...


def make_detect(detector: Detector, cropper: Cropper, *,
                tile_size: int, overlap: float) -> Stage:
    """Build the ``detect`` stage for a registry.

    ``tile_size``/``overlap`` come from the arm config; ``tile_windows``
    validates them on every frame. ``cropper`` is injected so the stage stays
    testable without touching the filesystem. The incoming boxes are
    ignored: detect is a source stage.
    """

    def detect_stage(ctx, _boxes):
        found: list[Box] = []
        for tile in tile_windows(ctx.image_size, tile_size, overlap):
            tile_path = cropper(ctx.frame_path, tile)
            for box in detector.detect(tile_path):
                xyxy = tile_to_frame(box.xyxy, tile, ctx.image_size)
                if xyxy[2] <= xyxy[0] or xyxy[3] <= xyxy[1]:
                    continue  # clamped away: zero area is not a box
                found.append(Box(box.cls, xyxy, box.score, box.sources))
        return found

    return detect_stage
