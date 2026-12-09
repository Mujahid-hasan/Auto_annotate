"""Arm experiment config schema and validation (Task 1.1).

Written first (TDD RED): ``experiment.config`` does not exist yet. The A1
config is read from the repo's ``configs/experiments/`` directory; every
rejection fixture is built in memory, never written to disk.
"""

import json
import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

A1_CONFIG = REPO / "configs" / "experiments" / "a1_detector.json"


def _valid_raw():
    """The A1 arm as a plain dict, for tests that mutate one thing."""
    return {
        "arm": "A1",
        "name": "detector_only",
        "seed": 0,
        "stages": [
            {"stage": "tile", "params": {"tile": 1024, "overlap": 0.2}},
            {"stage": "detect", "service": "yolo11l", "params": {"conf": 0.25}},
            {"stage": "nms", "params": {"iou": 0.5}},
            {"stage": "fuse", "params": {"rule": "all"}},
        ],
    }


def _rejection(raw):
    """Validate ``raw``, require a ValueError, and return its message."""
    from experiment.config import validate_arm_config

    with pytest.raises(ValueError) as exc:
        validate_arm_config(raw)
    return str(exc.value)


def test_valid_a1_config_loads_into_arm_config():
    from experiment.config import ArmConfig, validate_arm_config

    raw = json.loads(A1_CONFIG.read_text(encoding="utf-8"))
    config = validate_arm_config(raw)

    assert isinstance(config, ArmConfig)
    assert config.arm == "A1"
    assert config.name == "detector_only"
    assert config.seed == 0
    assert [stage.stage for stage in config.stages] == [
        "tile", "detect", "nms", "fuse"]
    assert config.thresholds == {}


def test_unknown_stage_name_is_rejected():
    raw = _valid_raw()
    raw["stages"].insert(2, {"stage": "polish", "params": {}})

    message = _rejection(raw)

    assert "polish" in message
    assert "stage" in message


def test_duplicate_stage_is_rejected():
    raw = _valid_raw()
    raw["stages"].append({"stage": "nms", "params": {"iou": 0.6}})

    message = _rejection(raw)

    assert "nms" in message
    assert "duplicate" in message


def test_missing_fuse_stage_is_rejected():
    raw = _valid_raw()
    raw["stages"] = [s for s in raw["stages"] if s["stage"] != "fuse"]

    message = _rejection(raw)

    assert "fuse" in message


def test_negative_conf_is_rejected():
    raw = _valid_raw()
    raw["stages"][1]["params"]["conf"] = -0.1

    message = _rejection(raw)

    assert "conf" in message
    assert "-0.1" in message
