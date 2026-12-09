import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "model_comparison"))

from folds import assign_folds, validate_folds, FoldError


def test_every_group_is_in_exactly_one_partition_per_fold():
    groups = [f"site-{i}" for i in range(7)]
    folds = assign_folds(groups, k=5)
    assert len(folds) == 5
    for fold in folds:
        seen = (set(fold["train_groups"]) | set(fold["val_groups"])
                | set(fold["test_groups"]))
        assert seen == set(groups)
        assert not (set(fold["train_groups"]) & set(fold["val_groups"]))
        assert not (set(fold["train_groups"]) & set(fold["test_groups"]))
        assert not (set(fold["val_groups"]) & set(fold["test_groups"]))


def test_assignment_is_deterministic_and_rotates_test_groups():
    groups = ["b", "a", "c", "d", "e", "f"]
    first = assign_folds(groups, k=5)
    assert first == assign_folds(list(reversed(groups)), k=5)  # sorted first
    tests = [g for fold in first for g in fold["test_groups"]]
    assert sorted(tests) == sorted(groups)  # every group tests exactly once


def test_fewer_groups_than_k_fails_closed():
    with pytest.raises(FoldError):
        assign_folds(["a", "b"], k=5)


def test_validate_rejects_overlap_and_empty_partitions():
    bad = [{"fold": 0, "train_groups": ["a"], "val_groups": ["a"], "test_groups": ["b"]}]
    with pytest.raises(FoldError):
        validate_folds(bad)
    empty = [{"fold": 0, "train_groups": ["a"], "val_groups": [], "test_groups": ["b"]}]
    with pytest.raises(FoldError):
        validate_folds(empty)


def test_k_below_three_fails_closed():
    with pytest.raises(FoldError):
        assign_folds(["a", "b", "c", "d"], k=2)


def test_non_string_group_ids_are_rejected():
    with pytest.raises(FoldError):
        assign_folds([0, "a", "b", "c", "d", "e"], k=5)
