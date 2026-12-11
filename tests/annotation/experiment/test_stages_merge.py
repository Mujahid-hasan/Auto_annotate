"""merge stage: same-class containment dedupe after nms.

``merge`` is the complement of ``nms``: nms suppresses at IoU >= threshold,
which never fires for a small box inside a big one (IoU = small / big).
``merge`` measures containment (intersection / smaller area) and keeps the
LARGER box of a duplicate cluster, so a tile-sized cab box is absorbed into
the whole-truck box. Same class only; the rule and threshold are bound by
``make_merge`` from the arm config, and the registry's allow-list rejects
anything else.
"""
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

FRAME = (2048, 1536)
CONFIGS = REPO / "configs" / "experiments"
TELEHANDLER_YAML = REPO / "configs" / "discriminators_telehandler.yaml"
PERSON_YAML = REPO / "configs" / "discriminators_person.yaml"
MIXER_YAML = REPO / "configs" / "discriminators_mixer.yaml"


def _box(cls="person", xyxy=(0, 0, 100, 100), score=0.5, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _ctx(image_size=FRAME, frame_path=Path("frame.jpg")):
    from experiment.stages import FrameContext

    return FrameContext(frame_path, image_size, "A4", 0, None)


def _config(stages, arm="A4"):
    from experiment.config import validate_arm_config

    return validate_arm_config(
        {"arm": arm, "name": "toy", "seed": 0, "stages": stages})


class FakeDetector:
    def detect(self, image_path):
        return []


class FakeSam3:
    def find_all(self, image_path, concept, min_score=0.0):
        return []


class FakeVerifier:
    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        return {}


def _tile_cropper(frame_path, tile):
    return frame_path


SERVICES = {
    "yolo11l": FakeDetector(),
    "sam3": FakeSam3(),
    "vlm": FakeVerifier(),
    "cropper": _tile_cropper,
}


# --- containment geometry --------------------------------------------------

def test_containment_is_one_when_one_box_holds_the_other():
    from experiment.stages.merge import containment

    big = (0.0, 0.0, 100.0, 100.0)
    small = (10.0, 10.0, 50.0, 50.0)

    assert containment(big, small) == 1.0
    assert containment(small, big) == 1.0  # symmetric in its arguments


def test_containment_is_the_shared_area_over_the_smaller_box():
    from experiment.stages.merge import containment

    # big 100x100; small (60, 0, 110, 20): area 1000, shared 40*20 = 800.
    assert containment((0, 0, 100, 100), (60, 0, 110, 20)) == pytest.approx(0.8)


def test_containment_of_disjoint_or_degenerate_boxes_is_zero():
    from experiment.stages.merge import containment

    assert containment((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0
    assert containment((0, 0, 10, 10), (5, 5, 5, 5)) == 0.0  # zero area


# --- merge: keep the larger box -------------------------------------------

def test_merge_keeps_the_larger_box_wholesale():
    """Geometry, score and class of the whole-object box are unchanged."""
    from experiment.stages.merge import merge_boxes

    big = _box("mixer", (0, 0, 100, 100), 0.4, ("detect",))
    small = _box("mixer", (10, 10, 50, 50), 0.9, ("find_all",))

    assert merge_boxes([small, big]) == [
        _box("mixer", big.xyxy, big.score, ("detect", "find_all"))]


def test_merge_merges_at_exactly_the_threshold():
    from experiment.stages.merge import merge_boxes

    big = _box("person", (0, 0, 100, 100), 0.9)
    just_inside = _box("person", (60, 0, 110, 20), 0.5)  # containment 0.8

    assert merge_boxes([big, just_inside]) == [big]


def test_merge_does_not_merge_below_the_threshold():
    from experiment.stages.merge import merge_boxes

    big = _box("person", (0, 0, 100, 100), 0.9)
    outside = _box("person", (60.5, 0, 110, 20), 0.5)  # containment 0.79

    assert merge_boxes([big, outside]) == [big, outside]


def test_merge_never_merges_different_classes():
    from experiment.stages.merge import merge_boxes

    person = _box("person", (0, 0, 100, 100), 0.9)
    mixer = _box("mixer", (10, 10, 50, 50), 0.8)

    assert merge_boxes([person, mixer]) == [person, mixer]


def test_merge_chains_containment_into_one_cluster():
    from experiment.stages.merge import merge_boxes

    a = _box("telehandler", (0, 0, 100, 100), 0.3)
    b = _box("telehandler", (0, 0, 80, 80), 0.6)
    c = _box("telehandler", (0, 0, 60, 60), 0.9)

    assert merge_boxes([c, b, a]) == [
        _box("telehandler", a.xyxy, a.score, ())]


def test_merge_keeps_the_higher_score_on_equal_area():
    from experiment.stages.merge import merge_boxes

    low = _box("person", (0, 0, 10, 10), 0.4)
    high = _box("person", (0, 0, 8, 12.5), 0.9)  # same area 100

    assert merge_boxes([low, high]) == [high]


def test_merge_keeps_the_earlier_box_on_equal_area_and_score():
    from experiment.stages.merge import merge_boxes

    first = _box("person", (0, 0, 10, 10), 0.5)
    second = _box("person", (0, 0, 8, 12.5), 0.5)  # same area, same score

    assert merge_boxes([first, second]) == [first]


def test_merge_of_nothing_is_nothing():
    from experiment.stages.merge import merge_boxes

    assert merge_boxes([]) == []


# --- merge: the stage ------------------------------------------------------

def test_merge_stage_records_the_merged_count():
    from experiment.stages.merge import make_merge

    ctx = _ctx()
    boxes = [
        _box("person", (0, 0, 100, 100)),
        _box("person", (10, 10, 50, 50)),
        _box("person", (500, 500, 510, 510)),
    ]

    out = make_merge()(ctx, boxes)

    assert len(out) == 2
    assert ctx.stage_counts["merge"] == {"merged": 1}


def test_make_merge_binds_the_config_threshold():
    from experiment.stages.merge import make_merge

    big = _box("person", (0, 0, 100, 100), 0.9)
    inside = _box("person", (60, 0, 110, 20), 0.5)  # containment 0.8
    pair = [big, inside]

    assert make_merge(threshold=0.8)(_ctx(), pair) == [big]
    assert make_merge(threshold=0.9)(_ctx(), pair) == pair


def test_default_threshold_is_0_8():
    from experiment.stages.merge import DEFAULT_THRESHOLD

    assert DEFAULT_THRESHOLD == 0.8


@pytest.mark.parametrize("threshold", [0, 0.0, -0.1, 1.5, True, "0.8"])
def test_merge_rejects_an_invalid_threshold(threshold):
    from experiment.stages.merge import merge_boxes

    with pytest.raises(ValueError, match="threshold"):
        merge_boxes([], threshold=threshold)


def test_merge_rejects_an_unknown_rule():
    from experiment.stages.merge import make_merge

    with pytest.raises(ValueError, match="containment"):
        make_merge("best_of")


# --- composition: merge runs after nms -------------------------------------

def test_merge_removes_what_nms_cannot():
    """IoU 0.16 < 0.5 keeps both boxes in nms; containment 1.0 merges them."""
    from experiment.arms.registry import build_registry

    big = _box("mixer", (0, 0, 100, 100), 0.9)
    small = _box("mixer", (10, 10, 50, 50), 0.8)
    config = _config([
        {"stage": "nms", "params": {"iou": 0.5}},
        {"stage": "merge", "params": {"rule": "containment",
                                      "threshold": 0.8}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    registry = build_registry(config, {})

    after_nms = registry["nms"](_ctx(), [big, small])
    after_merge = registry["merge"](_ctx(), after_nms)

    assert after_nms == [big, small]
    assert after_merge == [big]


# --- arm configs -----------------------------------------------------------

def _raw(filename):
    import json

    return json.loads((CONFIGS / filename).read_text(encoding="utf-8"))


def test_a4_find_all_merge_config_adds_merge_before_fuse():
    from experiment.arms.registry import build_registry
    from experiment.config import validate_arm_config

    config = validate_arm_config(_raw("a4_find_all_merge.json"))

    assert [stage.stage for stage in config.stages] == [
        "tile", "detect", "nms", "verify", "find_all", "merge", "fuse"]
    registry = build_registry(config, SERVICES)
    assert list(registry) == [stage.stage for stage in config.stages]


def test_a4_find_all_config_stays_canonical_without_merge():
    from experiment.config import validate_arm_config

    config = validate_arm_config(_raw("a4_find_all.json"))

    assert [stage.stage for stage in config.stages] == [
        "tile", "detect", "nms", "verify", "find_all", "fuse"]
    assert "merge" not in {stage.stage for stage in config.stages}


def test_a4_merge_config_rejects_a_typo_threshold_key():
    from experiment.arms.registry import build_registry
    from experiment.config import validate_arm_config

    raw = _raw("a4_find_all_merge.json")
    raw["stages"][-2]["params"] = {"rule": "containment", "thresold": 0.8}

    with pytest.raises(ValueError, match="thresold"):
        build_registry(validate_arm_config(raw), SERVICES)
