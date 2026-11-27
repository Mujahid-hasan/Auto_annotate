#!/usr/bin/env python3
"""Ticket #15: pinned metric estimators with honest dependency disclosure.

AP is the step estimator computed by ``sum(precision@t * delta recall@t)``,
pinned as v1 and equivalent to scikit-learn's ``average_precision_score`` when
equal scores are grouped into one threshold. scikit-learn is not installed on
this host and no dependency change is authorised in this ticket, so the pinned
equivalent is always active and the disclosure is published beside every
result. Trapezoidal AUPRC is a different estimator and is never mixed into the
AP ranking column.
"""

from __future__ import annotations

STEP_AP_VERSION = "v1"


def average_precision(labels: list[int], scores: list[float]) -> float:
    """Pinned step AP: one threshold per distinct score, ties grouped."""
    positives = sum(labels)
    if not positives:
        return 0.0
    ordered = sorted(zip(scores, labels), reverse=True)
    tp = fp = 0
    total = 0.0
    previous_recall = 0.0
    index = 0
    while index < len(ordered):
        threshold = ordered[index][0]
        while index < len(ordered) and ordered[index][0] == threshold:
            if ordered[index][1]:
                tp += 1
            else:
                fp += 1
            index += 1
        recall = tp / positives
        total += (tp / (tp + fp)) * (recall - previous_recall)
        previous_recall = recall
    return total


def ap_info(sklearn_version: str) -> dict:
    """Disclose exactly which estimator produced the AP column."""
    return {
        "name": f"pinned step-AP {STEP_AP_VERSION}",
        "sklearn_equivalent": "average_precision_score",
        "sklearn_version": sklearn_version,
        "active": True,
        "algorithm": "sum over distinct-score thresholds of precision * delta recall; exact ties grouped",
        "disclosure": (
            "pinned step-AP is active: scikit-learn is not installed here and no "
            "dependency change is authorised in this ticket. Exact score ties are "
            "grouped, matching sklearn average_precision_score; trapezoidal AUPRC "
            "is never mixed into this column."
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
