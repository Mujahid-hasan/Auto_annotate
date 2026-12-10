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

    assert ci["precision"].interval == (1.0, 1.0)
    assert ci["recall"].interval == (1.0, 1.0)
    assert ci["f1"].interval == (1.0, 1.0)
    assert ci["f1"].draws_kept == 1000


def test_constant_half_metric_has_ci_half_half():
    from experiment.matching import bootstrap_ci

    # tp = fp = fn on every frame: P = R = F1 = 0.5 in every draw.
    ci = bootstrap_ci(_counts([(1, 1, 1)] * 5))

    low, high = ci["precision"].interval
    assert (low, high) == (pytest.approx(0.5), pytest.approx(0.5))
    low, high = ci["recall"].interval
    assert (low, high) == (pytest.approx(0.5), pytest.approx(0.5))
    low, high = ci["f1"].interval
    assert (low, high) == (pytest.approx(0.5), pytest.approx(0.5))


def test_no_frames_or_no_evidence_yields_none_not_nan():
    from experiment.matching import FrameCounts, bootstrap_ci

    for payload in ([], [FrameCounts(), FrameCounts()]):
        ci = bootstrap_ci(payload)
        for metric in ("precision", "recall", "f1"):
            assert ci[metric].interval is None
            assert ci[metric].draws_kept == 0


def test_draws_without_a_denominator_are_skipped_per_metric():
    from experiment.matching import bootstrap_ci

    # Frame A is a hit only (precision defined), frame B is a gold miss only
    # (recall defined): a draw holding only B has no precision.
    ci = bootstrap_ci(_counts([(1, 0, 0), (0, 0, 1)]))

    # Skipping keeps only draws where A appears -> exactly 1.0. Filling the
    # undefined draws with 0 would give (0.0, 1.0) instead.
    assert ci["precision"].interval == (1.0, 1.0)

    # The mixed draw pools to tp=1, fp=0, fn=1 -> F1 = 2/3. Filling B-only
    # draws with 0 would drag the lower bound to 0.0.
    low, high = ci["f1"].interval
    assert low == pytest.approx(2 / 3)
    assert high == pytest.approx(1.0)


def test_n_must_be_positive():
    from experiment.matching import bootstrap_ci

    with pytest.raises(ValueError, match="n"):
        bootstrap_ci(_counts([(1, 0, 0)]), n=0)


# --- The two central invariants -------------------------------------------

def test_the_frame_is_the_resampling_unit():
    from experiment.matching import bootstrap_ci

    # One perfect frame and one all-miss frame: resampling whole frames can
    # only produce recall 0, 0.5 or 1, so the 2.5/97.5 percentiles hit both
    # ends exactly. Expanding the frames into six boxes would resample
    # individual boxes and narrow the interval to roughly [1/6, 5/6].
    ci = bootstrap_ci(_counts([(3, 0, 0), (0, 0, 3)]))

    assert ci["recall"].interval == (0.0, 1.0)


def test_the_aggregate_pools_counts_instead_of_averaging_frames():
    from experiment.matching import bootstrap_ci

    # The mixed draw pools tp=10, fp=0, fn=10 -> P=1, R=0.5, F1=2/3, while
    # the average of the two per-frame F1s (1.0 and undefined) would be 1.0.
    # Frame B has no precision, so under pooling the whole draw keeps a
    # denominator and the lower bound lands on the mixed value.
    ci = bootstrap_ci(_counts([(10, 0, 0), (0, 0, 10)]))

    low, high = ci["f1"].interval
    assert low == pytest.approx(2 / 3)
    assert high == pytest.approx(1.0)


# --- Conditioning ---------------------------------------------------------

def test_conditioning_is_reported_and_thin_intervals_are_suppressed():
    from experiment.matching import FrameCounts, bootstrap_ci

    # 19 empty frames dilute one informative frame: about a third of the
    # draws keep no denominator. Every kept draw is 1.0, so the interval
    # alone reads as certainty - the kept count is what exposes it.
    ci = bootstrap_ci([FrameCounts()] * 19 + [FrameCounts(1, 0, 0)])
    assert 0 < ci["precision"].draws_kept < 1000
    assert ci["precision"].interval == (1.0, 1.0)

    # One kept draw is suppressed: a zero-width interval from a single draw
    # is not evidence of stability.
    thin = bootstrap_ci([FrameCounts(1, 0, 0)], n=1)
    assert thin["precision"].draws_kept == 1
    assert thin["precision"].interval is None


# --- The interval itself --------------------------------------------------

def test_ci_level_is_95_percent():
    from experiment.matching import CI_LEVEL, bootstrap_ci

    assert CI_LEVEL == 0.95
    # Three frames, one perfect and two all-miss: the perfect draw is 1/27
    # (~3.7%) of the resamples, so it sits inside the 97.5% tail but outside
    # the 95% one. A 90% level or swapped tails would end the interval at
    # 2/3 or start it at 1.0 instead of 0.0.
    ci = bootstrap_ci(_counts([(3, 0, 0), (0, 0, 3), (0, 0, 3)]))

    assert ci["recall"].interval == (0.0, 1.0)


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
        low, high = plain[metric].interval
        dup_low, dup_high = doubled[metric].interval
        assert (dup_high - dup_low) < (high - low), metric
