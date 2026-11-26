#!/usr/bin/env python3
"""Ticket #15: pinned metric estimators with honest dependency disclosure.

AP is the step estimator computed by ``sum(precision@k * delta recall@k)``,
pinned as v1 and equivalent to scikit-learn's ``average_precision_score``.
scikit-learn is not installed on this host and no dependency change is
authorised in this ticket, so the pinned equivalent is always active and the
disclosure is published beside every result. Trapezoidal AUPRC is a different
estimator and is never mixed into the AP ranking column.
"""

from __future__ import annotations

STEP_AP_VERSION = "v1"


def average_precision(labels: list[int], scores: list[float]) -> float:
    """Pinned step AP: sum of precision at each positive times its recall step."""
    positives = sum(labels)
    if not positives:
        return 0.0
    order = sorted(range(len(labels)), key=lambda i: (-scores[i], i))
    tp = fp = 0
    total = 0.0
    for index in order:
        if labels[index]:
            tp += 1
            total += tp / (tp + fp)
        else:
            fp += 1
    return total / positives


def ap_info(sklearn_version: str) -> dict:
    """Disclose exactly which estimator produced the AP column."""
    return {
        "name": f"pinned step-AP {STEP_AP_VERSION}",
        "sklearn_equivalent": "average_precision_score",
        "sklearn_version": sklearn_version,
        "active": True,
        "algorithm": "sum over thresholds of precision(at k) * delta recall(at k)",
        "disclosure": (
            "pinned step-AP is active: scikit-learn is not installed here and no "
            "dependency change is authorised in this ticket. The pinned estimator "
            "is the same step AP as sklearn average_precision_score; trapezoidal "
            "AUPRC is never mixed into this column."
        ),
    }


def estimator_info(versions: dict, ece_bins: int = 10) -> dict:
    """Name one pinned estimator per metric; record versions truthfully."""
    ap = ap_info(versions.get("sklearn", "not installed"))
    return {
        "AP_PR_AUC": ap,
        "AP": ap,
        "ROC_AUC": {
            "name": "Mann-Whitney U",
            "sklearn_equivalent": "roc_auc_score",
            "active": True,
        },
        "Brier": {
            "name": "mean squared error",
            "sklearn_equivalent": "brier_score_loss",
            "active": True,
        },
        "ECE": {
            "name": "equal-width binning",
            "bins": ece_bins,
            "active": True,
            "ranking_criterion": False,
        },
        "trapezoidal_AUPRC": {
            "used": False,
            "reason": "different estimator; never mixed into the AP column",
        },
    }
