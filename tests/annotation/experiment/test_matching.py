"""Greedy one-to-one matching and the Section 5.1 metric helpers (Task 5.1).

Written first (TDD RED): ``experiment.matching`` does not exist yet. Pure
geometry only - no frame, no service and no file is touched.
"""

import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

CLASSES = ("person", "telehandler", "mixer")


def _det(cls, box):
    from experiment.matching import Det

    return Det(cls, tuple(float(value) for value in box))


# --- Greedy one-to-one matching -------------------------------------------

def test_greedy_matching_is_one_to_one():
    """Two predictions on one gold box: only one can match, the other is fp."""
    from experiment.matching import greedy_match

    gold = [_det("person", (0, 0, 10, 10))]
    predictions = [_det("person", (0, 0, 10, 10)),
                   _det("person", (0, 0, 9, 10))]

    result = greedy_match(predictions, gold)

    assert len(result.pairs) == 1
    assert (result.pairs[0].pred, result.pairs[0].gold) == (0, 0)
    assert result.pairs[0].iou == pytest.approx(1.0)
    assert result.unmatched_predictions == (1,)
    assert result.unmatched_gold == ()
    assert (result.tp, result.fp, result.fn) == (1, 1, 0)


def test_equal_iou_candidates_break_ties_by_input_order():
    """The documented tie-break: -IoU, then prediction index, then gold index."""
    from experiment.matching import greedy_match

    gold = [_det("person", (0, 0, 10, 10))]
    predictions = [_det("person", (0, 0, 10, 10)),
                   _det("person", (0, 0, 10, 10))]

    result = greedy_match(predictions, gold)

    assert [pair.pred for pair in result.pairs] == [0]
    assert result.unmatched_predictions == (1,)


def test_a_prediction_never_matches_another_class():
    from experiment.matching import greedy_match

    result = greedy_match([_det("person", (0, 0, 10, 10))],
                          [_det("telehandler", (0, 0, 10, 10))])

    assert result.pairs == ()
    assert (result.tp, result.fp, result.fn) == (0, 1, 1)


def test_iou_04_does_not_match_at_the_locked_05_threshold():
    from experiment.matching import IOU_THRESHOLD, greedy_match

    assert IOU_THRESHOLD == 0.5
    gold = [_det("person", (0, 0, 10, 10))]

    # IoU is exactly 0.4 (40 / 100).
    below = greedy_match([_det("person", (0, 0, 10, 4))], gold)
    assert below.pairs == ()

    # IoU is exactly 0.5 (50 / 100): the threshold is inclusive.
    boundary = greedy_match([_det("person", (0, 0, 10, 5))], gold)
    assert len(boundary.pairs) == 1


def test_the_threshold_is_a_parameter():
    from experiment.matching import greedy_match

    gold = [_det("person", (0, 0, 10, 10))]
    result = greedy_match([_det("person", (0, 0, 10, 4))], gold,
                          iou_threshold=0.4)
    assert len(result.pairs) == 1


# --- Per-class view of one frame -------------------------------------------

def test_match_frame_groups_by_class():
    from experiment.matching import match_frame

    predictions = [_det("person", (0, 0, 10, 10)),
                   _det("telehandler", (50, 50, 60, 60))]
    gold = [_det("person", (0, 0, 10, 10)), _det("mixer", (80, 80, 90, 90))]

    per_class = match_frame(predictions, gold)

    assert set(per_class) == set(CLASSES)
    assert (per_class["person"].tp, per_class["person"].fp,
            per_class["person"].fn) == (1, 0, 0)
    assert (per_class["telehandler"].tp, per_class["telehandler"].fp,
            per_class["telehandler"].fn) == (0, 1, 0)
    assert (per_class["mixer"].tp, per_class["mixer"].fp,
            per_class["mixer"].fn) == (0, 0, 1)


def test_unknown_class_is_rejected():
    from experiment.matching import match_frame

    with pytest.raises(ValueError, match="excavator"):
        match_frame([_det("excavator", (0, 0, 1, 1))], [])

    with pytest.raises(ValueError, match="excavator"):
        match_frame([], [_det("excavator", (0, 0, 1, 1))])


# --- Metric helpers --------------------------------------------------------

def test_precision_recall_f1_and_their_undefined_cases():
    from experiment.matching import f1, precision, recall

    assert precision(2, 3) == pytest.approx(0.4)
    assert recall(2, 1) == pytest.approx(2 / 3)
    assert f1(0.4, 2 / 3) == pytest.approx(0.5)

    # 0/0 has no value: "no prediction" is not "perfect precision".
    assert precision(0, 0) is None
    assert recall(0, 0) is None
    assert f1(None, 0.5) is None
    assert f1(0.5, None) is None


def test_percentile_linear_interpolation():
    from experiment.matching import percentile

    assert percentile([], 0.5) is None
    assert percentile([3.0], 0.9) == 3.0
    assert percentile([2.0, 0.8], 0.5) == pytest.approx(1.4)
    assert percentile([0.8, 2.0], 0.9) == pytest.approx(1.88)
    assert percentile([4, 1, 3, 2], 0.5) == pytest.approx(2.5)


def test_size_bucket_boundaries():
    from experiment.matching import size_bucket

    assert size_bucket(0.0) == "small"
    assert size_bucket(32.0 ** 2 - 0.01) == "small"
    assert size_bucket(32.0 ** 2) == "medium"
    assert size_bucket(96.0 ** 2 - 0.01) == "medium"
    assert size_bucket(96.0 ** 2) == "large"


def test_tightness_is_prediction_area_over_gold_area():
    from experiment.matching import tightness

    assert tightness((0, 0, 10, 5), (0, 0, 10, 10)) == pytest.approx(0.5)
    assert tightness((0, 0, 20, 20), (0, 0, 10, 10)) == pytest.approx(4.0)
    # A degenerate gold box cannot be a ratio denominator.
    assert tightness((0, 0, 10, 10), (0, 0, 0, 10)) is None


def test_tightness_summary_median_p90_and_in_range_share():
    from experiment.matching import tightness_summary

    summary = tightness_summary([0.8, 2.0])
    assert summary["n"] == 2
    assert summary["median"] == pytest.approx(1.4)
    assert summary["p90"] == pytest.approx(1.88)
    assert summary["in_range_share"] == pytest.approx(0.5)

    assert tightness_summary([]) == {
        "n": 0, "median": None, "p90": None, "in_range_share": None}

    custom = tightness_summary([0.5, 1.0], in_range=(0.5, 1.0))
    assert custom["in_range_share"] == pytest.approx(1.0)
