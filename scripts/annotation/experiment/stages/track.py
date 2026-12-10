"""track stage: propagate boxes from one frame to the next.

The Stage signature is pure ``(ctx, boxes) -> boxes``, so the cross-frame
memory lives in the stage object built by :func:`make_track`:
:class:`TrackStage` remembers the previous frame's boxes and path, and
``reset()`` clears them. Lifecycle: one instance per registry, therefore one
per run (``run_arm`` builds the registry per run); tests reset it explicitly.
Nothing is global, so two instances never share state, and the stage is
deterministic for the same frame sequence.

Association is one-to-one and greedy by IoU: a previous box and a current
box associate only when their classes are EQUAL and their IoU is at least
``iou_threshold`` (the plan's 0.3). A class is never changed - current boxes
pass through untouched, and a propagated box keeps the class (and score) of
the box it came from.

Unmatched previous boxes are PROPAGATED into the current frame: their
geometry is the previous box's (warped when a warp is available), and their
sources keep the origin's provenance and gain ``track``. Memory is one frame
deep: a propagated box is never re-propagated, because the state is the
boxes the pipeline produced for this frame, not the stage's output.

``require_anchor`` (A5) restricts propagation to boxes carrying a DETECTOR
anchor in their sources (``detect``; a tightened or verified box keeps it):
an unanchored box (e.g. a SAM3 ``find_all`` addition) may still be matched,
but never propagated. It bounds drift, it does not make frames adjacent:
the runner hands frames over in gold-manifest order, which is NOT temporal
adjacency - consecutive entries may come from different scenes or times -
and the stage cannot know whether two frames are really next to each other.
One-frame memory plus the anchor is the honest bound: on 30 s timelapse
gaps drift cannot accumulate, because a propagated box is never
re-propagated and the next frame is detected from scratch.

The optional ECC warp (:func:`ecc_warper`) aligns the previous frame to the
current one so camera motion does not break association. It needs OpenCV;
without it the warp is skipped (``warp_failed`` counted) and association
falls back to plain IoU. The warp is injectable, so tests exercise both
paths without cv2.

A frame-size change is a propagation boundary: the benchmark mixes source
resolutions (15224x5583 next to 7571x2619), and a box from a different-sized
frame is in a different coordinate space, so nothing is carried across the
change (``size_changed`` counted). Carried boxes are clamped to the current
frame on BOTH the warped and the unwarped path, and a box clamped away is
dropped (``dropped``) - plan Section 8.1 keeps every box inside the image.

Counts are the Stage's side output on ``ctx.stage_counts["track"]``:
``matched`` (previous boxes consumed by a current box), ``propagated``,
``unanchored`` (unmatched previous boxes not propagated because
``require_anchor`` found no detector anchor), ``warped``/``warp_failed``/
``warp_rejected`` (0/1: did the warp apply, was it unavailable, was its
correlation below ``min_cc``), ``warp_cc`` (the ECC correlation, 0.0 when none
was estimated), ``dropped`` (boxes clamped away) and ``size_changed`` (0/1:
propagation cut by a frame-size change).
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import NamedTuple, Protocol

from vlm import iou

from . import Box, FrameContext
from .tile import clamp_box

# Plan threshold: 0.3 for same-class association.
DEFAULT_IOU = 0.3
SOURCE = "track"

# The provenance tag of a detector-anchored box: the detector client tags its
# boxes "detect", and every later stage keeps the tags it was given.
ANCHOR_SOURCE = "detect"

# ECC's normalized correlation is 1 for identical images and around 0 for
# unrelated ones. Below half correlation the estimated warp explains less
# than half the signal, and a WRONG warp moves boxes away from their object
# - worse than no warp. Rejecting only costs a missed propagation (plain
# IoU still associates overlapping boxes), so the default errs toward
# safety; A5 can lower it once real frame pairs are measured.
DEFAULT_MIN_CC = 0.5

XYXY = tuple[float, float, float, float]
# 2x3 affine, row-major: (x, y) -> (a x + b y + c, d x + e y + f).
Affine = tuple[float, float, float, float, float, float]


class Warp(NamedTuple):
    """One estimated frame warp and its ECC correlation score.

    A warp is more than a matrix: ECC also reports how well the two frames
    correlate, and a converged ECC can still be meaningless between
    unrelated frames - the score is what lets the stage gate it.
    """

    affine: Affine
    cc: float


class Warper(Protocol):
    """Estimates the affine warp from the previous frame to this one."""

    def __call__(self, previous_path: Path, current_path: Path
                 ) -> Warp | None:
        """Previous-frame -> current-frame estimate, or None if unavailable."""


def _tagged(sources: tuple[str, ...], source: str) -> tuple[str, ...]:
    """Append one provenance tag, never duplicating an existing one."""
    if source in sources:
        return sources
    return sources + (source,)


def _threshold(iou_threshold: float) -> float:
    """One threshold, validated where it is bound."""
    if (isinstance(iou_threshold, bool)
            or not isinstance(iou_threshold, (int, float))
            or not 0.0 < iou_threshold <= 1.0):
        raise ValueError(
            "iou_threshold: expected a number in (0, 1], got "
            f"{iou_threshold!r}")
    return float(iou_threshold)


def _min_cc(min_cc: float) -> float:
    """The ECC correlation gate, validated where it is bound.

    ECC's normalized correlation is in [-1, 1]; a value outside that range
    cannot be a correlation, so a config typo is rejected instead of
    silently disabling or freezing the warp.
    """
    if (isinstance(min_cc, bool) or not isinstance(min_cc, (int, float))
            or not math.isfinite(min_cc) or not -1.0 <= min_cc <= 1.0):
        raise ValueError(
            f"min_cc: expected a number in [-1, 1], got {min_cc!r}")
    return float(min_cc)


def _require_anchor(value: bool) -> bool:
    """The anchor switch, validated where it is bound.

    Exactly a bool: ``"true"`` or ``1`` from a hand-edited config must not
    silently mean something other than what the arm pre-registered.
    """
    if not isinstance(value, bool):
        raise ValueError(
            f"require_anchor: expected a boolean, got {value!r}")
    return value


def warp_box(box: XYXY, affine: Affine) -> XYXY:
    """The axis-aligned box enclosing ``box``'s corners under ``affine``.

    A rotation or shear is not representable by an axis-aligned box, so the
    enclosing box is the safe answer: it never loses the object.
    """
    a, b, c, d, e, f = affine
    corners = ((box[0], box[1]), (box[2], box[1]),
               (box[0], box[3]), (box[2], box[3]))
    xs = [a * x + b * y + c for x, y in corners]
    ys = [d * x + e * y + f for x, y in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _cv2():
    """OpenCV, or None when it is not installed (the warp is optional)."""
    try:
        import cv2
    except ImportError:
        return None
    return cv2


def ecc_warper(previous_path: Path, current_path: Path, *,
               max_side: int = 512) -> Warp | None:
    """Estimate a frame warp previous -> current with OpenCV's ECC.

    Returns the affine and ECC's correlation score, or None when the warp
    cannot be trusted to exist at all.

    OpenCV's ``findTransformECC`` estimates W with
    ``template(x, y) ~ input(W(x, y))``, so with the previous frame as the
    template W maps previous-frame coordinates into the current frame -
    exactly what ``warp_box`` applies.

    Returns None when cv2 is unavailable, an image cannot be read, the two
    frames have different sizes, or ECC does not converge: the warp is
    best-effort and never fails a frame. A size mismatch is rejected rather
    than resized away - the benchmark mixes resolutions (15224x5583 next to
    7571x2619), so the x/y scales differ and an affine estimated on a
    resized copy cannot undo that; the result would be reported in the
    wrong frame's coordinates. Plain IoU is the honest fallback.
    Images are downscaled to ``max_side`` first - ECC is iterative and a
    full-resolution frame would make it uselessly slow, while alignment of a
    construction scene needs far less resolution; the translation is scaled
    back to full-resolution coordinates.
    """
    cv2 = _cv2()
    if cv2 is None:
        return None
    template = cv2.imread(str(previous_path), cv2.IMREAD_GRAYSCALE)
    target = cv2.imread(str(current_path), cv2.IMREAD_GRAYSCALE)
    if template is None or target is None:
        return None
    height, width = template.shape[:2]
    if target.shape[:2] != (height, width):
        return None
    scale = min(1.0, max_side / max(width, height))
    if scale < 1.0:
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        template = cv2.resize(template, size)
        target = cv2.resize(target, size)
    import numpy  # cv2's own dependency, needed only on this path

    warp = numpy.eye(2, 3, dtype=numpy.float32)
    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-4)
    try:
        cc, matrix = cv2.findTransformECC(
            template, target, warp, cv2.MOTION_EUCLIDEAN, criteria)
    except cv2.error:
        return None
    inverse = 1.0 / scale  # the linear part is scale-free; c/f are not
    a, b, c = (float(value) for value in matrix[0])
    d, e, f = (float(value) for value in matrix[1])
    return Warp((a, b, c * inverse, d, e, f * inverse), float(cc))


class TrackStage:
    """The stateful ``track`` stage; build it with :func:`make_track`.

    Lifecycle: one instance per registry per run. ``previous``,
    ``previous_path`` and ``previous_size`` start empty and ``reset()``
    clears them.
    """

    def __init__(self, warper: Warper | None, iou_threshold: float,
                 min_cc: float, require_anchor: bool = False):
        self.warper = warper
        self.iou_threshold = _threshold(iou_threshold)
        self.min_cc = _min_cc(min_cc)
        self.require_anchor = _require_anchor(require_anchor)
        self.reset()

    def reset(self) -> None:
        """Forget the previous frame (start of a run, or a test)."""
        self.previous: list[Box] = []
        self.previous_path: Path | None = None
        self.previous_size: tuple[int, int] | None = None

    def __call__(self, ctx: FrameContext, boxes: list[Box]) -> list[Box]:
        counts = {"matched": 0, "propagated": 0, "unanchored": 0,
                  "warped": 0, "warp_failed": 0, "warp_rejected": 0,
                  "warp_cc": 0.0, "dropped": 0, "size_changed": 0}
        carried = self._carried(ctx, counts)
        matched = self._matched(carried, boxes)
        counts["matched"] = len(matched)
        propagated: list[Box] = []
        for index, box in enumerate(carried):
            if index in matched:
                continue
            if self.require_anchor and ANCHOR_SOURCE not in box.sources:
                counts["unanchored"] += 1
                continue
            propagated.append(
                Box(box.cls, box.xyxy, box.score, _tagged(box.sources, SOURCE)))
        counts["propagated"] = len(propagated)
        # The next frame associates against THIS frame's own boxes, never
        # against propagated ones: propagation is one frame deep.
        self.previous = list(boxes)
        self.previous_path = ctx.frame_path
        self.previous_size = ctx.image_size
        ctx.stage_counts["track"] = counts
        return [*boxes, *propagated]

    def _carried(self, ctx: FrameContext,
                 counts: dict[str, int | float]) -> list[Box]:
        """The previous frame's boxes in this frame's coordinates."""
        if not self.previous:
            return []
        if (self.previous_size is not None
                and ctx.image_size != self.previous_size):
            # A different frame size is a different coordinate space: the
            # box means nothing here, and clamping it would fake a box.
            counts["size_changed"] = 1
            return []
        affine = None
        if self.warper is not None and self.previous_path is not None:
            estimate = self.warper(self.previous_path, ctx.frame_path)
            if estimate is None:
                counts["warp_failed"] = 1
            else:
                counts["warp_cc"] = estimate.cc
                if estimate.cc >= self.min_cc:
                    affine = estimate.affine
                    counts["warped"] = 1
                else:
                    # Converged but not trustworthy: keep plain IoU.
                    counts["warp_rejected"] = 1
        carried: list[Box] = []
        for box in self.previous:
            xyxy = box.xyxy if affine is None else warp_box(box.xyxy, affine)
            xyxy = clamp_box(xyxy, ctx.image_size)
            if xyxy[2] <= xyxy[0] or xyxy[3] <= xyxy[1]:
                counts["dropped"] += 1
                continue
            carried.append(Box(box.cls, xyxy, box.score, box.sources))
        return carried

    def _matched(self, carried: list[Box], boxes: list[Box]) -> set[int]:
        """Indexes of carried boxes consumed by a current box, one-to-one.

        Greedy by descending IoU; ties break on current then carried index,
        so the result is deterministic.
        """
        pairs = []
        for current_index, current in enumerate(boxes):
            for carried_index, previous in enumerate(carried):
                if current.cls != previous.cls:
                    continue
                overlap = iou(current.xyxy, previous.xyxy)
                if overlap >= self.iou_threshold:
                    pairs.append((overlap, current_index, carried_index))
        pairs.sort(key=lambda pair: (-pair[0], pair[1], pair[2]))
        used_current: set[int] = set()
        used_carried: set[int] = set()
        for _overlap, current_index, carried_index in pairs:
            if current_index in used_current or carried_index in used_carried:
                continue
            used_current.add(current_index)
            used_carried.add(carried_index)
        return used_carried


def make_track(warper: Warper | None = ecc_warper,
               *, iou_threshold: float = DEFAULT_IOU,
               min_cc: float = DEFAULT_MIN_CC,
               require_anchor: bool = False) -> TrackStage:
    """Build the ``track`` stage for a registry.

    ``warper`` defaults to the ECC warp; pass None to disable warping, or a
    fake in tests. ``min_cc`` is the ECC correlation gate: a warp below it is
    recorded (``warp_cc``) but not applied (``warp_rejected``), so boxes are
    associated and propagated on plain IoU instead. The default 0.5 is
    conservative - see ``DEFAULT_MIN_CC``. ``require_anchor`` restricts
    propagation to boxes carrying a detector anchor in their sources (A5);
    it does not make consecutive frames temporally adjacent - see the module
    docstring. The returned stage keeps one frame of state - see
    :class:`TrackStage` - so build it once per run and reset it between runs.
    """
    return TrackStage(warper, iou_threshold, min_cc, require_anchor)
