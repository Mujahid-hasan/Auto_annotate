"""Tile windows and exact frame-coordinate conversion.

The plan's whole-frame rule: a stage consumes and produces boxes in FRAME
coordinates; tiling is an internal detail. The ``tile`` stage name has no
``(ctx, boxes) -> boxes`` meaning of its own - a tile is not a ``Box``,
whose class is one of the three canonical labels - so this module is a pure
geometry helper that ``detect`` (Task 3.2) consumes: plan the windows with
:func:`tile_windows`, crop each one, then map the tile-local detections
back with :func:`tile_to_frame`. The registry wiring (Task 3.5) uses those
real semantics instead of faking a stage that would have to abuse
``Box.cls``.

Conversions clamp to the frame, so a box produced from a tile is always
inside the image bounds (the plan's property matrix, Section 8.1). The
window plan itself reuses ``vlm.tiles``; this module never rewrites it.
"""
from __future__ import annotations

from vlm import tiles

XYXY = tuple[float, float, float, float]
Rect = tuple[int, int, int, int]


def tile_windows(
        image_size: tuple[int, int], size: int,
        overlap: float) -> list[Rect]:
    """The tile rectangles covering a frame, row by row, top-left first.

    ``vlm.tiles`` steps by ``int(size * (1 - overlap))`` and clamps each
    window to the frame, so the last row/column may be narrower and every
    window lies inside the frame. Inputs are validated here because the
    shared helper assumes sane ones: a zero size would step one pixel at a
    time and an overlap of 1 would never advance.
    """
    width, height = image_size
    if width <= 0 or height <= 0:
        raise ValueError(
            f"image_size: expected positive (w, h), got {image_size!r}")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ValueError(f"size: expected a positive integer, got {size!r}")
    if not 0.0 <= overlap < 1.0:
        raise ValueError(
            f"overlap: expected a fraction in [0, 1), got {overlap!r}")
    return tiles(width, height, size, overlap)


def clamp_box(box: XYXY, image_size: tuple[int, int]) -> XYXY:
    """Clamp a box to the frame: every coordinate in [0, w] x [0, h].

    Coordinates are clamped independently (callers pass x1 <= x2 and
    y1 <= y2, as Box does); an int box stays int, so integer round trips
    are exact.
    """
    width, height = image_size
    x1, y1, x2, y2 = box
    return (
        min(max(x1, 0), width),
        min(max(y1, 0), height),
        min(max(x2, 0), width),
        min(max(y2, 0), height),
    )


def tile_to_frame(
        box: XYXY, tile: Rect, image_size: tuple[int, int]) -> XYXY:
    """Map a tile-local box to frame coordinates, clamped to the frame.

    ``tile`` is one rectangle from :func:`tile_windows`; its top-left
    corner is the local origin. For a box inside the tile the clamp is a
    no-op and the mapping is exact (integer coordinates round-trip).
    """
    x0, y0 = tile[0], tile[1]
    x1, y1, x2, y2 = box
    return clamp_box((x0 + x1, y0 + y1, x0 + x2, y0 + y2), image_size)


def frame_to_tile(box: XYXY, tile: Rect) -> XYXY:
    """Map a frame box to a tile's local coordinates (no clamp).

    The inverse of :func:`tile_to_frame` for any box inside the tile.
    """
    x0, y0 = tile[0], tile[1]
    x1, y1, x2, y2 = box
    return (x1 - x0, y1 - y0, x2 - x0, y2 - y0)
