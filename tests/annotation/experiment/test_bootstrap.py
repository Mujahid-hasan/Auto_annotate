"""Bootstrap CIs over frames (Task 5.2).

Written first (TDD RED): ``experiment.matching`` has no bootstrap yet. The
frame is the resampling unit - all of a frame's boxes stay together - and
the aggregate recomputed per draw is the same pooled P/R/F1 score_arm
reports, never an average of per-frame values.
"""

import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

# Heterogeneous frames: one shared fixture so every test resamples the same
# frame-level distribution.
FRAMES = [
    (3, 0, 1),
    (1, 2, 0),
    (0, 1, 2),
    (2, 2, 2),
    (4, 1, 0),
    (0, 0, 1),
    (1, 1, 1),
    (5, 0, 0),
]


def _counts(rows):
    from experiment.matching import FrameCounts

    return [FrameCounts(tp, fp, fn) for tp, fp, fn in rows]


# --- The input contract ----------------------------------------------------

def test_frame_counts_pool_and_carry_a_match_result():
    from experiment.matching import Det, FrameCounts, greedy_match

    result = greedy_match(
        [Det("person", (0, 0, 10, 10))],
        [Det("person", (0, 0, 10, 10)), Det("person", (50, 50, 60, 60))])

    counts = FrameCounts.from_match(result)
    assert (counts.tp, counts.fp, counts.fn) == (1, 0, 1)

    pooled = counts + FrameCounts(1, 2, 0)
    assert (pooled.tp, pooled.fp, pooled.fn) == (2, 2, 1)


# --- Degenerate cases ------------------------------------------------------

def test_perfect_classifier_has_ci_1_1():
    from experiment.matching import bootstrap_ci

    ci = bootstrap_ci(_counts([(1, 0, 0)] * 5))

    assert ci["precision"] == [1.0, 1.0]
    assert ci["recall"] == [1.0, 1.0]
    assert ci["f1"] == [1.0, 1.0]


def test_constant_half_metric_has_ci_half_half():
    from experiment.matching import bootstrap_ci

    # tp = fp = fn on every frame: P = R = F1 = 0.5 in every draw.
    ci = bootstrap_ci(_counts([(1, 1, 1)] * 5))

    assert ci["precision"] == [pytest.approx(0.5)] * 2
    assert ci["recall"] == [pytest.approx(0.5)] * 2
    assert ci["f1"] == [pytest.approx(0.5)] * 2


def test_no_frames_or_no_evidence_yields_none_not_nan():
    from experiment.matching import FrameCounts, bootstrap_ci

    undefined = {"precision": None, "recall": None, "f1": None}

    assert bootstrap_ci([]) == undefined
    # Scored frames with no boxes at all: every draw is 0/0.
    assert bootstrap_ci([FrameCounts(), FrameCounts()]) == undefined


def test_draws_without_a_denominator_are_skipped_per_metric():
    import math

    from experiment.matching import bootstrap_ci

    # One frame with false positives only (precision defined) and one with
    # gold misses only (recall defined): most draws lack one denominator.
    ci = bootstrap_ci(_counts([(0, 2, 0), (0, 0, 1)]), n=200, seed=3)

    # Every defined draw scores 0: the skipped draws never become NaN.
    for metric in ("precision", "recall", "f1"):
        low, high = ci[metric]
        assert math.isfinite(low) and math.isfinite(high)
        assert (low, high) == (0.0, 0.0)


def test_n_must_be_positive():
    from experiment.matching import bootstrap_ci

    with pytest.raises(ValueError, match="n"):
        bootstrap_ci(_counts([(1, 0, 0)]), n=0)


# --- Determinism -----------------------------------------------------------

def test_same_seed_is_deterministic_and_never_uses_the_global_rng():
    import random

    from experiment.matching import bootstrap_ci

    frames = _counts(FRAMES)
    first = bootstrap_ci(frames, n=200, seed=7)

    random.seed(1234)
    random.random()
    state = random.getstate()
    second = bootstrap_ci(frames, n=200, seed=7)

    assert second == first
    assert random.getstate() == state


def test_a_different_seed_draws_a_different_bootstrap():
    from experiment.matching import bootstrap_ci

    frames = _counts(FRAMES)

    assert bootstrap_ci(frames, n=200, seed=1) != bootstrap_ci(
        frames, n=200, seed=2)


# --- Sanity of the width ----------------------------------------------------

def test_ci_width_shrinks_when_frames_are_duplicated():
    from experiment.matching import bootstrap_ci

    frames = _counts(FRAMES)
    plain = bootstrap_ci(frames, n=500, seed=20261209)
    doubled = bootstrap_ci(frames + frames, n=500, seed=20261209)

    # Duplicating every frame doubles the resampling universe: the point
    # estimate is unchanged but the bootstrap spread must shrink.
    for metric in ("precision", "recall", "f1"):
        low, high = plain[metric]
        dup_low, dup_high = doubled[metric]
        assert (dup_high - dup_low) < (high - low), metric
