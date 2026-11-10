"""Scoring math for Phase 0 (ticket 08). Pure functions, no I/O.

Definitions follow docs/verification/PHASE-0-PLAN.md §9–§11:
- uncertain is a deferral, never counted wrong;
- touches = (flagged + false accepts) / all crops;
- the dial defers every verdict whose confidence is below the threshold;
- the bar is fixed: FA <= 1% decision line, touches <= 30% PASS / <= 50% MARGINAL.
"""

import re

Z95 = 1.96
FA_DECISION_LIMIT = 0.01
TOUCHES_PASS = 0.30
TOUCHES_MARGINAL = 0.50
FLAG_ALL_THRESHOLD = 1.01  # confidence is documented 0.0-1.0


def wilson95(k, n):
    if n == 0:
        return None
    if not 0 <= k <= n:
        raise ValueError(f"impossible count {k}/{n}")
    z2 = Z95 * Z95
    p = k / n
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = Z95 * ((p * (1 - p) / n + z2 / (4 * n * n)) ** 0.5) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def rate(k, n):
    return {
        "numerator": k,
        "denominator": n,
        "rate": k / n if n else None,
        "wilson95": wilson95(k, n),
    }


def score(items, threshold):
    """items: dicts with status (good/bad), verdict, confidence."""
    n_good = sum(1 for i in items if i["status"] == "good")
    n_bad = sum(1 for i in items if i["status"] == "bad")
    n_all = len(items)
    flagged = fa = fr = auto_accept = auto_reject = 0
    for i in items:
        if i["verdict"] == "uncertain" or i["confidence"] < threshold:
            flagged += 1
        elif i["verdict"] == "good":
            auto_accept += 1
            if i["status"] == "bad":
                fa += 1
        elif i["verdict"] == "bad":
            auto_reject += 1
            if i["status"] == "good":
                fr += 1
    return {
        "threshold": threshold,
        "n_all": n_all,
        "n_good": n_good,
        "n_bad": n_bad,
        "n_flagged": flagged,
        "n_auto_accept": auto_accept,
        "n_auto_reject": auto_reject,
        "false_accept": rate(fa, n_bad),
        "false_reject": rate(fr, n_good),
        "flag": rate(flagged, n_all),
        "coverage": rate(n_all - flagged, n_all),
        "touches": rate(flagged + fa, n_all),
    }


def sweep(items):
    thresholds = sorted({i["confidence"] for i in items} | {FLAG_ALL_THRESHOLD})
    return [score(items, t) for t in thresholds]


def recommend_dial(rows, fa_limit=FA_DECISION_LIMIT):
    """Min touches among thresholds meeting the FA limit; ties -> lowest threshold."""
    eligible = [
        r for r in rows
        if r["false_accept"]["rate"] is not None
        and r["false_accept"]["rate"] <= fa_limit
    ]
    if not eligible:
        return {"threshold": None, "classification": "FAIL", "fa_limit": fa_limit,
                "reason": "no threshold meets the false-accept limit"}
    best = min(eligible, key=lambda r: (r["touches"]["rate"], r["threshold"]))
    touches = best["touches"]["rate"]
    if touches <= TOUCHES_PASS:
        classification = "PASS"
    elif touches <= TOUCHES_MARGINAL:
        classification = "MARGINAL"
    else:
        classification = "FAIL"
    return {**best, "classification": classification, "fa_limit": fa_limit}


def normalize_seen(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", str(value).strip().lower()) or None


def uncertain_cause(checklist, seen_class, target_class):
    seen = normalize_seen(seen_class)
    # config keys use underscores; model self-reports use spaces
    target = re.sub(r"[\s_]+", " ", str(target_class).strip().lower())
    if (checklist or {}).get("competing_structure") == "yes":
        return "class_ambiguity"
    if seen is not None and seen != target:
        return "class_ambiguity"
    return "unusable_crop"


def baseline_scores(items):
    out = {}
    for verdict in ("good", "bad", "uncertain"):
        forced = [{**i, "verdict": verdict, "confidence": 1.0} for i in items]
        out[f"always_{verdict}"] = score(forced, 0.0)
    return out