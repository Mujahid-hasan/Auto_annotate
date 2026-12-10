"""fuse stage: the terminal consolidation of a frame's boxes.

``fuse`` is the last stage of every arm (``TERMINAL_STAGE``): it applies
the arm's final keep rule and merges the duplicate boxes that several
stages produced for the same object.

The rule keeps boxes by provenance:

* ``all`` keeps every box;
* ``verified_only`` keeps only boxes whose ``sources`` contain ``verify``
  - a verifier confirmed them.

``verified_only`` treats an unverified box as unverified even when the
reason is a service error: ``verify`` follows error rule E1 and keeps an
errored box unchanged (no ``verify`` tag, ``verify_error`` counted), so the
terminal rule drops it here. That is fail-closed by design - the terminal
rule never claims evidence the verifier did not produce - and the verify
stage's ``verify_error`` count keeps the loss visible in the run's stage
counts rather than silent.

The rule is applied FIRST and duplicates are merged among the survivors:
a box the rule rejected can never come back through a merge, and a
rejected box's looser geometry can never become the kept one.

Merging is same-class only: boxes of different classes are different
objects (or a disagreement about one object, which a terminal stage must
not resolve by silently changing a class). Two same-class boxes merge
when ``iou(a.xyxy, b.xyxy) >= iou_threshold`` (0.5 by default). The merged
box is the TIGHTER one - the smaller area, a tie keeping the earlier box -
geometry, class and score included; its sources are the union in
first-appearance order over the input. Merging is greedy in input order:
a box joins the first cluster it overlaps, and clusters chain through
their merged geometry.

Counts are the Stage's side output on ``ctx.stage_counts["fuse"]``:
``rule_dropped`` (boxes the rule removed) and ``merged`` (boxes absorbed
into an earlier duplicate).
"""
from __future__ import annotations

from vlm import iou

from . import Box, Stage

# Plan value: duplicates at IoU >= 0.5 are the same object.
DEFAULT_IOU = 0.5

RULES = ("all", "verified_only")

# The provenance tag that makes a box "verified".
VERIFIED_SOURCE = "verify"


def _area(box: Box) -> float:
    x1, y1, x2, y2 = box.xyxy
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def _checked_rule(rule: str) -> str:
    if rule not in RULES:
        raise ValueError(
            f"rule: expected one of {', '.join(RULES)}, got {rule!r}")
    return rule


def _checked_iou(iou_threshold: float) -> float:
    if (isinstance(iou_threshold, bool)
            or not isinstance(iou_threshold, (int, float))
            or not 0.0 < iou_threshold <= 1.0):
        raise ValueError(
            "iou_threshold: expected a number in (0, 1], got "
            f"{iou_threshold!r}")
    return float(iou_threshold)


def _kept_by_rule(box: Box, rule: str) -> bool:
    return rule == "all" or VERIFIED_SOURCE in box.sources


def _union(first: tuple[str, ...], second: tuple[str, ...]
           ) -> tuple[str, ...]:
    """First-appearance union: ``first`` first, then ``second``'s new tags."""
    return first + tuple(tag for tag in second if tag not in first)


def _merge_duplicates(
        boxes: list[Box], iou_threshold: float) -> tuple[list[Box], int]:
    """Merge same-class duplicates; return (boxes, absorbed count)."""
    merged_boxes: list[Box] = []
    absorbed = 0
    for box in boxes:
        for index, known in enumerate(merged_boxes):
            if (known.cls == box.cls
                    and iou(known.xyxy, box.xyxy) >= iou_threshold):
                tighter = known if _area(known) <= _area(box) else box
                merged_boxes[index] = Box(
                    tighter.cls, tighter.xyxy, tighter.score,
                    _union(known.sources, box.sources))
                absorbed += 1
                break
        else:
            merged_boxes.append(box)
    return merged_boxes, absorbed


def make_fuse(
        rule: str = "all", *,
        iou_threshold: float = DEFAULT_IOU) -> Stage:
    """Build the ``fuse`` stage for a registry.

    ``rule`` is the arm config's final keep rule and ``iou_threshold``
    the duplicate-merge threshold; both are validated here, where they
    are bound, because the Stage signature carries no parameters.
    """
    rule = _checked_rule(rule)
    iou_threshold = _checked_iou(iou_threshold)

    def fuse_stage(ctx, boxes):
        kept = [box for box in boxes if _kept_by_rule(box, rule)]
        merged, absorbed = _merge_duplicates(kept, iou_threshold)
        ctx.stage_counts["fuse"] = {
            "rule_dropped": len(boxes) - len(kept),
            "merged": absorbed,
        }
        return merged

    return fuse_stage
