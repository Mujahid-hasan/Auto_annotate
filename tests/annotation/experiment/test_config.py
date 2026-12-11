"""Arm experiment config schema and validation (Task 1.1).

Written first (TDD RED): ``experiment.config`` does not exist yet. The A1
config is read from the repo's ``configs/experiments/`` directory; every
rejection fixture is a deep copy of it, mutated in memory.
"""

import copy
import json
import re
import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

A1_CONFIG = REPO / "configs" / "experiments" / "a1_detector.json"
A4_CONFIG = REPO / "configs" / "experiments" / "a4_find_all.json"


def _valid_raw():
    """The committed A1 arm as a mutable dict, so tests cannot drift from it."""
    return copy.deepcopy(json.loads(A1_CONFIG.read_text(encoding="utf-8")))


def _rejection(raw, match):
    """Validate ``raw``, require a ValueError matching ``match``, return it."""
    from experiment.config import validate_arm_config

    with pytest.raises(ValueError, match=re.escape(match)) as exc:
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
    assert [stage.service for stage in config.stages] == [
        None, "yolo11l", None, None]
    assert [stage.params for stage in config.stages] == [
        {"tile": 640, "overlap": 0.25},
        {"conf": 0.25},
        {"iou": 0.5},
        {"rule": "all"},
    ]
    assert config.thresholds == raw["thresholds"]


def test_thresholds_pass_through():
    from experiment.config import validate_arm_config

    raw = _valid_raw()
    raw["thresholds"] = {"person": 0.5, "telehandler": 0.6}

    config = validate_arm_config(raw)

    assert config.thresholds == {"person": 0.5, "telehandler": 0.6}


def test_validated_config_copies_mutable_containers():
    from experiment.config import validate_arm_config

    raw = _valid_raw()
    raw["thresholds"] = {"person": 0.5}
    config = validate_arm_config(raw)

    # Mutating the source must not reach into the "frozen" config.
    raw["stages"][1]["params"]["conf"] = 0.9
    raw["thresholds"]["person"] = 0.1

    assert config.stages[1].params == {"conf": 0.25}
    assert config.thresholds == {"person": 0.5}


def test_unknown_stage_name_is_rejected():
    raw = _valid_raw()
    raw["stages"].insert(2, {"stage": "polish", "params": {}})

    message = _rejection(raw, "stages[2].stage")

    assert "polish" in message


def test_duplicate_stage_is_rejected():
    raw = _valid_raw()
    raw["stages"].append({"stage": "nms", "params": {"iou": 0.6}})

    message = _rejection(raw, "stages[4].stage")

    assert "nms" in message
    assert "duplicate" in message


def test_missing_fuse_stage_is_rejected():
    raw = _valid_raw()
    raw["stages"] = [s for s in raw["stages"] if s["stage"] != "fuse"]

    message = _rejection(raw, "stages: the terminal stage")

    assert "fuse" in message


def test_fuse_not_last_is_rejected():
    raw = _valid_raw()
    raw["stages"] = [
        {"stage": "fuse", "params": {}},
        {"stage": "tile", "params": {}},
    ]

    message = _rejection(raw, "stages: the terminal stage")

    assert "'fuse'" in message
    assert "tile" in message


def test_negative_conf_is_rejected():
    raw = _valid_raw()
    raw["stages"][1]["params"]["conf"] = -0.1

    message = _rejection(raw, "stages[1].params.conf")

    assert "-0.1" in message


def test_out_of_range_min_score_is_rejected():
    raw = json.loads(A4_CONFIG.read_text(encoding="utf-8"))
    find_all = next(
        stage for stage in raw["stages"] if stage["stage"] == "find_all")
    find_all["params"]["min_score"] = 1.5

    message = _rejection(raw, "min_score")

    assert "1.5" in message


def test_empty_service_is_rejected():
    raw = _valid_raw()
    raw["stages"][1]["service"] = ""

    message = _rejection(raw, "stages[1].service")

    assert "''" in message


def test_unknown_top_level_key_is_rejected():
    raw = _valid_raw()
    raw["tresholds"] = {"person": 0.5}

    message = _rejection(raw, "tresholds")

    assert "{'person': 0.5}" in message


def test_unknown_stage_key_is_rejected():
    """A typo on the stage object must not fall back to defaults."""
    raw = _valid_raw()
    raw["stages"][2] = {
        "stage": "nms", "servcie": "yolo11l", "params": {"iou": 0.5}}

    message = _rejection(raw, "stages[2].servcie")

    assert "servcie" in message


def test_service_on_a_stage_that_does_not_use_one_is_rejected():
    raw = _valid_raw()
    raw["stages"][2]["service"] = "yolo11l"  # nms talks to no service

    message = _rejection(raw, "stages[2].service")

    assert "nms" in message


def test_missing_seed_is_rejected():
    raw = _valid_raw()
    del raw["seed"]

    _rejection(raw, "seed: missing required integer")
