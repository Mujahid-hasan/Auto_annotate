"""Class-wise non-maximum suppression over whole-frame boxes.

The ``nms`` stage is a pure ``(ctx, boxes) -> boxes`` function, so it is a
real Stage. ``vlm.nms`` already owns the greedy suppression loop; this
module adds only the class split (a person box must never suppress a
telehandler) and the ``Box`` typing.

The IoU threshold comes from the arm config
(``{"stage": "nms", "params": {"iou": 0.5}}``), but the Stage signature
carries no parameters: :func:`make_nms` binds the threshold into the
registry callable (Task 3.5).
"""
from __future__ import annotations

from vlm import nms as _greedy_nms

from . import Box, Stage

DEFAULT_IOU = 0.5


def _threshold(iou_threshold: float) -> float:
    """One threshold, validated where it is first bound or used."""
    if (isinstance(iou_threshold, bool)
            or not isinstance(iou_threshold, (int, float))
            or not 0.0 < iou_threshold <= 1.0):
        raise ValueError(
            "iou_threshold: expected a number in (0, 1], got "
            f"{iou_threshold!r}")
    return float(iou_threshold)


def nms_boxes(
        boxes: list[Box], iou_threshold: float = DEFAULT_IOU) -> list[Box]:
    """Keep the highest-scoring box of every same-class overlap cluster.

    Each class is greedily suppressed independently after sorting by
    descending score (stable, so equal scores keep input order). As in
    ``vlm.nms`` a box is kept only when its IoU with every kept box is
    strictly below the threshold, so no two kept boxes of one class have
    IoU > threshold. Output: classes in first-appearance order, highest
    score first within a class. Deterministic for the same input.
    """
    _threshold(iou_threshold)
    by_class: dict[str, list[tuple[float, int, Box]]] = {}
    for index, box in enumerate(boxes):
        by_class.setdefault(box.cls, []).append((-box.score, index, box))
    kept: list[Box] = []
    for candidates in by_class.values():
        ordered = sorted(candidates, key=lambda item: (item[0], item[1]))
        for _xyxy, box in _greedy_nms(
                [(box.xyxy, box) for _, _, box in ordered],
                thr=iou_threshold):
            kept.append(box)
    return kept


def make_nms(iou_threshold: float = DEFAULT_IOU) -> Stage:
    """Build the ``nms`` stage for a registry, with the config threshold.

    The runner calls stages as ``stage(ctx, boxes)`` only, so the arm
    config's ``params.iou`` is bound here once instead of per frame.
    """
    _threshold(iou_threshold)

    def nms_stage(ctx, boxes):
        return nms_boxes(boxes, iou_threshold)

    return nms_stage
