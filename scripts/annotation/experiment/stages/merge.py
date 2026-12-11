"""Same-class containment merge over whole-frame boxes.

Tiling produces one box per tile for a single large object: a mixer truck
seen through four overlapping tiles can yield a whole-truck box plus a
cab-sized box inside it. Class-wise ``nms`` at IoU 0.5 cannot merge that
pair - IoU is intersection over union, and a small box inside a big one
scores ``small / big``, far below 0.5 - so the duplicates survive to the
final boxes.

``merge`` complements ``nms`` with the other overlap measure:
``containment = intersection / min(area_a, area_b)``, which is 1.0 when
one box fully holds the other. Two same-class boxes with containment at or
above the threshold (0.8 by default) are duplicates of one object, and the
LARGER box is kept: it is the one that covers the whole object, while the
smaller one is a part (a cab, a wheel) seen through a single tile. Boxes of
different classes are never merged.

Clustering is transitive (union-find over the qualifying pairs), then each
cluster keeps one representative: largest area, then highest score, then
earliest position. The representative keeps its own geometry, score and
class; its ``sources`` become the first-appearance union of the cluster's
sources. Counts are the Stage's side output on ``ctx.stage_counts["merge"]``:
``merged`` (boxes absorbed into a representative).

The rule and threshold come from the arm config
(``{"stage": "merge", "params": {"rule": "containment", "threshold": 0.8}}``),
but the Stage signature carries no parameters: :func:`make_merge` binds them
into the registry callable, like :func:`experiment.stages.nms.make_nms`.
"""
from __future__ import annotations

from vlm import area

from . import Box, Stage

# A contained box is a duplicate when at least this share of it lies inside
# the other one. 0.8 keeps partial-box cases (crop-truncated parts) out.
DEFAULT_THRESHOLD = 0.8

RULES = ("containment",)


def _intersection(
        a: tuple[float, float, float, float],
        b: tuple[float, float, float, float]) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0.0 or height <= 0.0:
        return 0.0
    return width * height


def containment(
        a: tuple[float, float, float, float],
        b: tuple[float, float, float, float]) -> float:
    """Intersection over the smaller area: 1.0 when one box holds the other.

    Symmetric in its arguments, in [0, 1]; a degenerate (zero-area) box
    contains nothing, so the value is 0.0.
    """
    smaller = min(area(a), area(b))
    if smaller <= 0.0:
        return 0.0
    return _intersection(a, b) / smaller


def _checked_rule(rule: str) -> str:
    if rule not in RULES:
        raise ValueError(
            f"rule: expected one of {', '.join(RULES)}, got {rule!r}")
    return rule


def _checked_threshold(threshold: float) -> float:
    """One threshold, validated where it is first bound or used."""
    if (isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not 0.0 < threshold <= 1.0):
        raise ValueError(
            "threshold: expected a number in (0, 1], got "
            f"{threshold!r}")
    return float(threshold)


def _union(first: tuple[str, ...], second: tuple[str, ...]
           ) -> tuple[str, ...]:
    """First-appearance union: ``first`` first, then ``second``'s new tags."""
    return first + tuple(tag for tag in second if tag not in first)


def _cluster(boxes: list[Box], threshold: float) -> list[list[int]]:
    """Transitive same-class containment clusters, in first-appearance order."""
    parent = list(range(len(boxes)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first in range(len(boxes)):
        for second in range(first + 1, len(boxes)):
            if boxes[first].cls != boxes[second].cls:
                continue
            if containment(boxes[first].xyxy, boxes[second].xyxy) < threshold:
                continue
            root_first, root_second = find(first), find(second)
            if root_first != root_second:
                parent[root_second] = root_first

    clusters: dict[int, list[int]] = {}
    for index in range(len(boxes)):
        clusters.setdefault(find(index), []).append(index)
    return list(clusters.values())


def _representative(cluster: list[int], boxes: list[Box]) -> int:
    """Largest area, then highest score, then earliest box."""
    return max(cluster, key=lambda index: (
        area(boxes[index].xyxy), boxes[index].score, -index))


def merge_boxes(
        boxes: list[Box], rule: str = "containment",
        threshold: float = DEFAULT_THRESHOLD) -> list[Box]:
    """Merge same-class containment duplicates, keeping the larger box.

    Deterministic: clusters are emitted in first-appearance order and each
    keeps one representative (see :func:`_representative`), whose sources
    are the union of the cluster's sources.
    """
    _checked_rule(rule)
    _checked_threshold(threshold)
    merged: list[Box] = []
    for cluster in _cluster(boxes, threshold):
        keeper = _representative(cluster, boxes)
        sources = boxes[keeper].sources
        for index in cluster:
            if index != keeper:
                sources = _union(sources, boxes[index].sources)
        merged.append(Box(
            boxes[keeper].cls, boxes[keeper].xyxy, boxes[keeper].score,
            sources))
    return merged


def make_merge(
        rule: str = "containment",
        threshold: float = DEFAULT_THRESHOLD) -> Stage:
    """Build the ``merge`` stage for a registry, with the config parameters.

    The runner calls stages as ``stage(ctx, boxes)`` only, so the arm
    config's ``params.rule``/``params.threshold`` are bound here once
    instead of per frame; both are validated now.
    """
    rule = _checked_rule(rule)
    threshold = _checked_threshold(threshold)

    def merge_stage(ctx, boxes):
        merged = merge_boxes(boxes, rule, threshold)
        ctx.stage_counts["merge"] = {"merged": len(boxes) - len(merged)}
        return merged

    return merge_stage
