"""Greedy one-to-one matching and the Section 5.1 metric helpers.

The matching rule is locked by the plan (Section 2, decision 3): greedy
one-to-one at IoU >= 0.5, per class. A prediction and a gold box can only
match when their classes are equal, so a person box never consumes a
telehandler's gold.

Determinism: every candidate pair is ranked by ``(-IoU, prediction index,
gold index)`` and accepted only when neither box is matched yet. The ranking
is part of the contract - with equal IoUs the earlier prediction wins - so
the same input always produces the same pairs.

Only pure geometry lives here: no frame, no service, no file is read.
score_arm.py feeds these functions from the run artifacts.
"""
from __future__ import annotations

from dataclasses import dataclass

from vlm import area, iou

# The plan's locked matching threshold (Section 2, decision 3).
IOU_THRESHOLD = 0.5

# The three canonical classes of the experiment.
CLASSES = ("person", "telehandler", "mixer")

# Size buckets by GOLD box area in px^2 (plan 5.1): 32^2 and 96^2 split them.
SMALL_MAX_AREA = 32.0 * 32.0
MEDIUM_MAX_AREA = 96.0 * 96.0
SIZE_BUCKETS = ("small", "medium", "large")


@dataclass(frozen=True)
class Det:
    """One box handed to matching: canonical class + frame-coordinate xyxy.

    Deliberately smaller than the stage ``Box``: a gold reference has no
    score or sources, so matching must not pretend it does.
    """

    cls: str
    xyxy: tuple[float, float, float, float]


@dataclass(frozen=True)
class Pair:
    """One accepted match, by index into the prediction and gold lists."""

    pred: int
    gold: int
    iou: float


@dataclass(frozen=True)
class MatchResult:
    """The outcome of one one-to-one matching pass."""

    pairs: tuple[Pair, ...] = ()
    unmatched_predictions: tuple[int, ...] = ()
    unmatched_gold: tuple[int, ...] = ()

    @property
    def tp(self) -> int:
        return len(self.pairs)

    @property
    def fp(self) -> int:
        return len(self.unmatched_predictions)

    @property
    def fn(self) -> int:
        return len(self.unmatched_gold)


def greedy_match(predictions: list[Det], gold: list[Det],
                 iou_threshold: float = IOU_THRESHOLD) -> MatchResult:
    """Greedy one-to-one matching of same-class boxes at IoU >= threshold.

    All pairs at or above the threshold are ranked by ``(-IoU, prediction
    index, gold index)``; walking that ranking and skipping already used
    boxes yields a one-to-one assignment: a gold box is never matched twice.
    """
    candidates: list[tuple[float, int, int]] = []
    for pred_index, prediction in enumerate(predictions):
        for gold_index, target in enumerate(gold):
            if prediction.cls != target.cls:
                continue
            overlap = iou(prediction.xyxy, target.xyxy)
            if overlap >= iou_threshold:
                candidates.append((overlap, pred_index, gold_index))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    used_predictions: set[int] = set()
    used_gold: set[int] = set()
    pairs: list[Pair] = []
    for overlap, pred_index, gold_index in candidates:
        if pred_index in used_predictions or gold_index in used_gold:
            continue
        used_predictions.add(pred_index)
        used_gold.add(gold_index)
        pairs.append(Pair(pred_index, gold_index, overlap))
    pairs.sort(key=lambda pair: pair.pred)

    return MatchResult(
        pairs=tuple(pairs),
        unmatched_predictions=tuple(
            index for index in range(len(predictions))
            if index not in used_predictions),
        unmatched_gold=tuple(
            index for index in range(len(gold)) if index not in used_gold),
    )


def _check_classes(name: str, boxes: list[Det], classes: tuple[str, ...]) -> None:
    for index, box in enumerate(boxes):
        if box.cls not in classes:
            raise ValueError(
                f"{name}[{index}].class: unknown class {box.cls!r}; "
                f"expected one of {', '.join(classes)}")


def match_frame(predictions: list[Det], gold: list[Det],
                iou_threshold: float = IOU_THRESHOLD,
                classes: tuple[str, ...] = CLASSES) -> dict[str, MatchResult]:
    """One frame's matching, split per class.

    Every class in ``classes`` gets an entry - an empty ``MatchResult`` when
    it has no boxes - so an absent class is an explicit zero, not a missing
    key. Pair indices stay relative to the full frame lists, so a caller can
    always trace a pair back to its box.
    """
    _check_classes("predictions", predictions, classes)
    _check_classes("gold", gold, classes)
    overall = greedy_match(predictions, gold, iou_threshold=iou_threshold)

    per_class: dict[str, MatchResult] = {}
    for cls in classes:
        per_class[cls] = MatchResult(
            pairs=tuple(pair for pair in overall.pairs
                        if predictions[pair.pred].cls == cls),
            unmatched_predictions=tuple(
                index for index in overall.unmatched_predictions
                if predictions[index].cls == cls),
            unmatched_gold=tuple(
                index for index in overall.unmatched_gold
                if gold[index].cls == cls),
        )
    return per_class


# --- Metric helpers --------------------------------------------------------

def precision(tp: int, fp: int) -> float | None:
    """tp/(tp+fp), or None when no prediction was made (0/0 has no value)."""
    total = tp + fp
    return tp / total if total else None


def recall(tp: int, fn: int) -> float | None:
    """tp/(tp+fn), or None when the frame set has no gold box for the class."""
    total = tp + fn
    return tp / total if total else None


def f1(precision_value: float | None, recall_value: float | None) -> float | None:
    """Harmonic mean, or None unless both inputs are defined."""
    if precision_value is None or recall_value is None:
        return None
    total = precision_value + recall_value
    if total == 0:
        return 0.0
    return 2 * precision_value * recall_value / total


def percentile(values: list[float], p: float) -> float | None:
    """Percentile with linear interpolation between ranks; None if empty.

    Matches the common definition (position ``(n-1)*p``): the median of two
    values is their mean, not the larger one.
    """
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * p
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + fraction * (ordered[upper] - ordered[lower])


def size_bucket(box_area: float) -> str:
    """small (< 32^2), medium (32^2-96^2), large (>= 96^2) by box area."""
    if box_area < SMALL_MAX_AREA:
        return "small"
    if box_area < MEDIUM_MAX_AREA:
        return "medium"
    return "large"


def tightness(pred_xyxy, gold_xyxy) -> float | None:
    """pred_area / gold_area for one matched pair; None for a degenerate gold.

    > 1 means the prediction is looser than the gold box, < 1 tighter.
    """
    gold_area = area(gold_xyxy)
    if gold_area <= 0:
        return None
    return area(pred_xyxy) / gold_area


def tightness_summary(ratios: list[float],
                      in_range: tuple[float, float] = (0.7, 1.4)) -> dict:
    """The Section 5.1 tightness distribution: median, P90 and range share."""
    if not ratios:
        return {"n": 0, "median": None, "p90": None, "in_range_share": None}
    low, high = in_range
    inside = sum(1 for ratio in ratios if low <= ratio <= high)
    return {
        "n": len(ratios),
        "median": percentile(ratios, 0.5),
        "p90": percentile(ratios, 0.9),
        "in_range_share": inside / len(ratios),
    }
