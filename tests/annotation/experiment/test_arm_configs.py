"""Arm configs A0-A5 and the pre-registered bars (Task 4.1).

Written first (TDD RED): the six configs and ``bars.json`` did not exist when
this file was written.

The arm files are the pre-registered scientific contract, so this test is
stricter than "the JSON parses":

* every config validates through the schema (``validate_arm_config``);
* every stage of every arm is implemented by the real registry, built with
  fake services - including the per-stage parameter allow-list, so a typo
  like ``ioul`` can never silently fall back to a default;
* the DAG of each arm is pinned: A0/A1 are single-source controls, and A2-A5
  each add exactly one stage from Phase 3;
* A5's ``track`` declares ``require_anchor: true`` (the plan's risk
  mitigation against 30 s timelapse drift);
* each arm pre-declares at most two alternative threshold configs, each one
  an override of an existing stage with a bound parameter only;
* ``bars.json`` carries B1/B2/B3/B5 with exactly the Section 5.2 values.
"""
import json
import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

CONFIGS = REPO / "configs" / "experiments"
ARM_FILES = (
    "a0_vlm_only.json",
    "a1_detector.json",
    "a2_tighten.json",
    "a3_verify.json",
    "a4_find_all.json",
    "a5_track.json",
)
TELEHANDLER_YAML = REPO / "configs" / "discriminators_telehandler.yaml"
PERSON_YAML = REPO / "configs" / "discriminators_person.yaml"
MIXER_YAML = REPO / "configs" / "discriminators_mixer.yaml"

# The arm table (plan Section 4) as a DAG: A2-A5 each add one Phase 3 stage.
EXPECTED_STAGES = {
    "a0_vlm_only.json": ["tile", "detect", "nms", "fuse"],
    "a1_detector.json": ["tile", "detect", "nms", "fuse"],
    "a2_tighten.json": ["tile", "detect", "nms", "tighten", "fuse"],
    "a3_verify.json": ["tile", "detect", "nms", "verify", "fuse"],
    "a4_find_all.json": ["tile", "detect", "nms", "verify", "find_all",
                         "fuse"],
    "a5_track.json": ["tile", "detect", "nms", "verify", "find_all", "track",
                      "fuse"],
}


# --- Fakes: every service is a stub, no network and no frame is opened -------

class FakeDetector:
    def detect(self, image_path):
        return []


class FakeSam3:
    def tighten(self, image_path, box, cls):
        return box

    def find_all(self, image_path, concept, min_score=0.0):
        return []


class FakeVerifier:
    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        return {}


def _tile_cropper(frame_path, tile):
    return frame_path


SERVICES = {
    "yolo11l": FakeDetector(),
    "vlm_propose": FakeDetector(),
    "sam3": FakeSam3(),
    "vlm": FakeVerifier(),
    "cropper": _tile_cropper,
}


def _raw(filename):
    return json.loads((CONFIGS / filename).read_text(encoding="utf-8"))


def _config(filename):
    from experiment.config import validate_arm_config

    return validate_arm_config(_raw(filename))


# --- The six arms -----------------------------------------------------------

@pytest.mark.parametrize("filename", ARM_FILES)
def test_every_arm_config_validates(filename):
    config = _config(filename)

    assert config.arm == "A" + filename[1]
    assert config.name
    assert config.seed == 0
    assert config.stages[-1].stage == "fuse"


@pytest.mark.parametrize("filename", ARM_FILES)
def test_every_stage_in_every_arm_exists_in_the_registry(filename):
    from experiment.arms.registry import build_registry

    config = _config(filename)

    registry = build_registry(config, SERVICES)

    assert list(registry) == [stage.stage for stage in config.stages]
    assert all(callable(stage) for stage in registry.values())


@pytest.mark.parametrize("filename", ARM_FILES)
def test_the_arm_dag_is_the_planned_composition(filename):
    assert [stage.stage for stage in _config(filename).stages] == (
        EXPECTED_STAGES[filename])


@pytest.mark.parametrize("filename", ARM_FILES)
def test_every_arm_has_at_most_two_threshold_configs(filename):
    """Plan 5.3: at most two pre-declared alternatives per arm.

    Each entry is one alternative configuration: a name -> {stage: params}
    override map. The as-written config is the primary and is not repeated,
    so the map holds at most two alternatives.
    """
    from experiment.arms.registry import STAGE_PARAMS

    config = _config(filename)
    stages = {stage.stage for stage in config.stages}

    assert len(config.thresholds) <= 2
    for variant, overrides in config.thresholds.items():
        assert variant
        assert isinstance(overrides, dict) and overrides, variant
        for stage, params in overrides.items():
            assert stage in stages, (variant, stage)
            assert isinstance(params, dict) and params, (variant, stage)
            assert set(params) <= STAGE_PARAMS[stage], (variant, stage)


@pytest.mark.parametrize("filename", [
    "a3_verify.json", "a4_find_all.json", "a5_track.json"])
def test_verify_arms_bind_a_discriminator_for_every_class(filename):
    """verify.specs covers all three classes; mixer's yaml names the dataset
    class (concrete_mixer_truck), reconciled by the registry's alias map."""
    config = _config(filename)
    verify = next(stage for stage in config.stages if stage.stage == "verify")

    assert verify.params["specs"] == {
        "telehandler": str(TELEHANDLER_YAML.relative_to(REPO)).replace("\\", "/"),
        "person": str(PERSON_YAML.relative_to(REPO)).replace("\\", "/"),
        "mixer": str(MIXER_YAML.relative_to(REPO)).replace("\\", "/"),
    }


def test_a0_reuses_the_propose_prompt_tiling():
    """A0 is the propose.py pipeline: its SAHI geometry is propose's default.

    The prompt parameters themselves (upscale, resample, box rule, token
    budget) live in propose.py and are reused by its service adapter; they
    are not duplicated into the arm config, where no stage would bind them.
    """
    config = _config("a0_vlm_only.json")
    tile = next(stage for stage in config.stages if stage.stage == "tile")
    detect = next(stage for stage in config.stages if stage.stage == "detect")

    assert tile.params == {"tile": 640, "overlap": 0.25}
    assert detect.service == "vlm_propose"
    assert detect.params == {}


def test_a5_track_requires_a_detector_anchor():
    from experiment.arms.registry import build_registry

    config = _config("a5_track.json")
    track = next(stage for stage in config.stages if stage.stage == "track")

    assert track.params["require_anchor"] is True
    assert build_registry(config, SERVICES)["track"].require_anchor is True


# --- threshold variants are real, applicable configs ------------------------

@pytest.mark.parametrize("filename", ARM_FILES)
def test_every_threshold_variant_applies_and_rebuilds(filename):
    from experiment.arms.registry import build_registry
    from experiment.config import apply_thresholds

    config = _config(filename)
    for variant in config.thresholds:
        applied = apply_thresholds(config, variant)
        build_registry(applied, SERVICES)  # allow-list and value checks
        overrides = config.thresholds[variant]
        for stage in applied.stages:
            base = next(s for s in config.stages if s.stage == stage.stage)
            assert stage.params == {
                **base.params, **overrides.get(stage.stage, {})}


def test_apply_thresholds_rejects_an_unknown_variant():
    from experiment.config import apply_thresholds

    with pytest.raises(ValueError, match="nope"):
        apply_thresholds(_config("a1_detector.json"), "nope")


def test_apply_thresholds_rejects_a_stage_not_in_the_arm():
    from experiment.config import apply_thresholds, validate_arm_config

    raw = _raw("a1_detector.json")
    raw["thresholds"]["track"] = {"track": {"iou": 0.2}}

    with pytest.raises(ValueError, match="track"):
        apply_thresholds(validate_arm_config(raw), "track")


def test_a_threshold_variant_with_a_bad_value_fails_when_rebuilt():
    from experiment.arms.registry import build_registry
    from experiment.config import apply_thresholds, validate_arm_config

    raw = _raw("a1_detector.json")
    raw["thresholds"]["broken"] = {"detect": {"conf": 1.5}}

    with pytest.raises(ValueError, match="conf"):
        build_registry(
            apply_thresholds(validate_arm_config(raw), "broken"), SERVICES)


def test_a_threshold_variant_with_a_typo_key_fails_when_rebuilt():
    from experiment.arms.registry import build_registry
    from experiment.config import apply_thresholds, validate_arm_config

    raw = _raw("a1_detector.json")
    raw["thresholds"]["typo"] = {"detect": {"cnof": 0.25}}

    with pytest.raises(ValueError, match="cnof"):
        build_registry(
            apply_thresholds(validate_arm_config(raw), "typo"), SERVICES)


# --- bars.json: Section 5.2, verbatim ---------------------------------------

def test_bars_are_exactly_the_plan_section_5_2_values():
    bars = json.loads(
        (CONFIGS / "bars.json").read_text(encoding="utf-8"))

    assert bars["iou_threshold"] == 0.5
    assert set(bars["bars"]) == {"B1", "B2", "B3", "B5"}
    assert bars["bars"]["B1"] == {
        "metric": "recall",
        "per_class_min": {"person": 0.85, "mixer": 0.85,
                          "telehandler": 0.90},
    }
    assert bars["bars"]["B2"] == {
        "metric": "precision",
        "per_class_min": {"person": 0.80, "mixer": 0.80,
                          "telehandler": 0.80},
    }
    assert bars["bars"]["B3"] == {"metric": "micro_f1", "min": 0.82}
    assert bars["bars"]["B5"] == {
        "metric": "mean_iou",
        "min": 0.65,
        "tightness_range": [0.7, 1.4],
        "tightness_min_share": 0.90,
    }
