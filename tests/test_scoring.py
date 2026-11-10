"""Tests for the scoring math in scripts/scoring.py (ticket 08).

This is the second agreed test seam. Nothing here tests model behaviour:
only Wilson intervals, rate arithmetic, dial semantics, and the mechanical
recommendation against the fixed bar.
"""

import pytest

from scoring import (  # noqa: E402
    baseline_scores,
    recommend_dial,
    score,
    sweep,
    uncertain_cause,
    wilson95,
)


def item(status, verdict, confidence):
    return {"status": status, "verdict": verdict, "confidence": confidence}


# --- Wilson interval -------------------------------------------------------


def test_wilson_zero_of_201():
    lo, hi = wilson95(0, 201)
    assert lo == 0.0
    assert hi == pytest.approx(0.018753, abs=1e-5)


def test_wilson_half_of_ten():
    lo, hi = wilson95(5, 10)
    assert lo == pytest.approx(0.23659, abs=1e-4)
    assert hi == pytest.approx(0.76341, abs=1e-4)


def test_wilson_all_of_ten():
    lo, hi = wilson95(10, 10)
    assert lo == pytest.approx(0.72247, abs=1e-4)
    assert hi == 1.0


def test_wilson_empty_denominator():
    assert wilson95(0, 0) is None


def test_wilson_rejects_impossible_counts():
    with pytest.raises(ValueError):
        wilson95(5, 4)
    with pytest.raises(ValueError):
        wilson95(-1, 4)


# --- Rate arithmetic -------------------------------------------------------


def test_rate_carries_numerator_denominator_interval():
    result = score([item("bad", "good", 0.9), item("bad", "bad", 0.9)], 0.0)
    fa = result["false_accept"]
    assert fa["numerator"] == 1
    assert fa["denominator"] == 2
    assert fa["rate"] == 0.5
    lo, hi = fa["wilson95"]
    assert lo == pytest.approx(wilson95(1, 2)[0])
    assert hi == pytest.approx(wilson95(1, 2)[1])


def test_uncertain_is_never_wrong():
    items = [item("bad", "uncertain", 0.9), item("good", "uncertain", 0.0)]
    result = score(items, 0.0)
    assert result["false_accept"]["numerator"] == 0
    assert result["false_accept"]["denominator"] == 1
    assert result["false_reject"]["numerator"] == 0
    assert result["false_reject"]["denominator"] == 1
    assert result["flag"]["rate"] == 1.0
    assert result["touches"]["rate"] == 1.0


def test_touches_counts_flags_plus_false_accepts_not_false_rejects():
    items = [
        item("bad", "good", 0.9),   # false accept -> touched
        item("good", "bad", 0.9),   # false reject -> discarded, not touched
        item("good", "uncertain", 0.9),  # flagged -> touched
    ]
    result = score(items, 0.0)
    assert result["touches"]["numerator"] == 2
    assert result["touches"]["denominator"] == 3
    assert result["false_reject"]["numerator"] == 1


def test_threshold_defers_below_and_keeps_at_or_above():
    items = [item("good", "good", 0.85), item("good", "good", 0.9)]
    at = score(items, 0.85)
    assert at["n_flagged"] == 0
    above = score(items, 0.9)
    assert above["n_flagged"] == 1
    assert above["flag"]["numerator"] == 1


def test_uncertain_flagged_at_any_threshold():
    result = score([item("good", "uncertain", 1.0)], 0.0)
    assert result["n_flagged"] == 1


def test_coverage_is_complement_of_flag():
    items = [item("good", "good", 0.9)] * 3 + [item("bad", "uncertain", 0.5)]
    result = score(items, 0.0)
    assert result["coverage"]["numerator"] == 3
    assert result["coverage"]["rate"] == 0.75
    assert result["flag"]["rate"] == 0.25


def test_empty_population_rates_are_none():
    result = score([item("good", "good", 0.9)], 0.0)
    assert result["false_accept"]["denominator"] == 0
    assert result["false_accept"]["rate"] is None
    assert result["false_accept"]["wilson95"] is None


# --- Dial sweep -------------------------------------------------------------


def test_sweep_covers_full_range_including_flag_all():
    items = [item("good", "good", 0.3), item("bad", "bad", 0.9),
             item("good", "good", 0.9)]
    rows = sweep(items)
    thresholds = [r["threshold"] for r in rows]
    assert thresholds == sorted(set(thresholds))
    assert thresholds[0] == 0.3
    assert thresholds[-1] > 0.9
    assert rows[0]["n_flagged"] == 0
    assert rows[-1]["n_flagged"] == 3
    flags = [r["n_flagged"] for r in rows]
    assert flags == sorted(flags)


def test_sweep_row_rates_match_direct_score():
    items = [item("bad", "good", 0.6), item("bad", "good", 0.95),
             item("bad", "bad", 0.9), item("good", "good", 0.9)]
    for row in sweep(items):
        direct = score(items, row["threshold"])
        assert row["false_accept"] == direct["false_accept"]
        assert row["touches"] == direct["touches"]


# --- Mechanical recommendation ----------------------------------------------


def test_recommendation_picks_min_touches_under_fa_bar():
    items = (
        [item("bad", "good", 0.6)]          # 1 FA of 100 bad = exactly 1%
        + [item("bad", "bad", 0.9)] * 99
        + [item("good", "good", 0.9)] * 50
        + [item("good", "good", 0.5)] * 50
    )
    rec = recommend_dial(sweep(items))
    # t=0.5: FA 1/100 (eligible), nothing flagged, touches 1/200 -> cheapest
    # t=0.9: FA 0 but 51 flagged, touches 51/200 -> worse
    assert rec["threshold"] == 0.5
    assert rec["touches"]["rate"] == pytest.approx(1 / 200)
    assert rec["classification"] == "PASS"


def test_recommendation_boundary_30_percent_is_pass():
    items = ([item("bad", "bad", 0.9)] * 10
             + [item("good", "good", 0.9)] * 4
             + [item("good", "uncertain", 0.9)] * 6)
    rec = recommend_dial(sweep(items))
    assert rec["touches"]["rate"] == pytest.approx(0.3)
    assert rec["classification"] == "PASS"


def test_recommendation_marginal_between_30_and_50():
    items = ([item("bad", "bad", 0.9)] * 10
             + [item("good", "good", 0.9)] * 2
             + [item("good", "uncertain", 0.9)] * 8)
    rec = recommend_dial(sweep(items))
    assert rec["touches"]["rate"] == pytest.approx(0.4)
    assert rec["classification"] == "MARGINAL"


def test_recommendation_fail_when_no_threshold_meets_fa_bar():
    items = [item("bad", "good", 0.9)] * 2 + [item("bad", "bad", 0.9)] * 8
    rec = recommend_dial(sweep(items))
    # only the flag-all sentinel has FA 0, touches 100% -> FAIL
    assert rec["classification"] == "FAIL"


def test_recommendation_informational_limits():
    items = ([item("bad", "good", 0.95)] * 2
             + [item("bad", "bad", 0.9)] * 98
             + [item("good", "good", 0.9)] * 100)
    rows = sweep(items)
    # at 1%: only flag-all is eligible (FA crops sit at the top confidence)
    assert recommend_dial(rows, fa_limit=0.01)["classification"] == "FAIL"
    rec2 = recommend_dial(rows, fa_limit=0.02)
    assert rec2["threshold"] == 0.9
    assert rec2["false_accept"]["rate"] == pytest.approx(0.02)


# --- Uncertain cause split ---------------------------------------------------


def test_cause_other_vehicle_is_class_ambiguity():
    assert uncertain_cause({"competing_structure": "no"}, "forklift", "telehandler") == "class_ambiguity"


def test_cause_competing_structure_is_class_ambiguity():
    assert uncertain_cause({"competing_structure": "yes"}, "telehandler", "telehandler") == "class_ambiguity"


def test_cause_partial_target_crop_is_unusable():
    assert uncertain_cause(
        {"competing_structure": "no", "crop_quality": "partial"}, "telehandler", "telehandler"
    ) == "unusable_crop"


def test_cause_null_seen_is_unusable():
    assert uncertain_cause({"competing_structure": "no"}, None, "telehandler") == "unusable_crop"


def test_cause_normalizes_seen_class():
    assert uncertain_cause({"competing_structure": "no"}, "  Telehandler ", "telehandler") == "unusable_crop"
    assert uncertain_cause({"competing_structure": "no"}, "wheel loader", "telehandler") == "class_ambiguity"


# --- Trivial baselines --------------------------------------------------------


def test_always_uncertain_baseline_touches_everything():
    items = [item("good", "bad", 0.9), item("bad", "good", 0.9)]
    base = baseline_scores(items)
    assert base["always_uncertain"]["touches"]["rate"] == 1.0
    assert base["always_uncertain"]["false_accept"]["numerator"] == 0


def test_always_good_baseline_accepts_every_bad_crop():
    items = [item("good", "bad", 0.9)] * 3 + [item("bad", "good", 0.9)] * 2
    base = baseline_scores(items)
    assert base["always_good"]["false_accept"]["rate"] == 1.0
    assert base["always_good"]["touches"]["numerator"] == 2
    assert base["always_bad"]["false_reject"]["rate"] == 1.0
    assert base["always_bad"]["false_accept"]["rate"] == 0.0