"""Grouped site/camera folds: a group is whole inside one partition."""
from __future__ import annotations

from collections.abc import Iterable


class FoldError(Exception):
    """The groups cannot be split honestly."""


def assign_folds(groups: Iterable[str], k: int) -> list[dict]:
    """Deterministic rotation: fold i tests groups[i::k], validates groups[(i+1)%k::k]."""
    values = list(groups)
    for group in values:
        if not isinstance(group, str) or not group:
            raise FoldError(f"group ids must be non-empty strings, got {group!r}")
    unique = sorted(set(values))
    if k < 3:
        raise FoldError(f"k must be >= 3 for train/val/test, got {k}")
    if len(unique) < k:
        raise FoldError(f"{len(unique)} groups cannot fill k={k} folds")
    folds = []
    for i in range(k):
        test_groups = unique[i::k]
        val_groups = unique[(i + 1) % k::k]
        used = set(test_groups) | set(val_groups)
        train_groups = [g for g in unique if g not in used]
        folds.append({"fold": i, "train_groups": train_groups,
                      "val_groups": val_groups, "test_groups": test_groups})
    validate_folds(folds)
    return folds


def validate_folds(folds) -> None:
    if not isinstance(folds, list) or not folds:
        raise FoldError("folds must be a non-empty list")
    for fold in folds:
        if not isinstance(fold, dict):
            raise FoldError("each fold must be an object")
        parts = {name: fold.get(f"{name}_groups") for name in ("train", "val", "test")}
        for name, value in parts.items():
            if not isinstance(value, list) or not value:
                raise FoldError(f"fold {fold.get('fold')} has an empty {name} partition")
        train, val, test = (set(parts[n]) for n in ("train", "val", "test"))
        if train & val or train & test or val & test:
            raise FoldError(f"fold {fold.get('fold')} has a group in two partitions")
        if not all(isinstance(g, str) and g for g in train | val | test):
            raise FoldError("group ids must be non-empty strings")
