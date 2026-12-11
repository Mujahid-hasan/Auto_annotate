"""fuse stage and per-run arm registry (Task 3.5).

Written first (TDD RED): ``experiment.stages.fuse`` and
``experiment.arms.registry`` did not exist when this file was written.

``fuse`` is the terminal stage: it applies the arm's keep rule
(``all`` / ``verified_only``) and merges same-class duplicates at
IoU >= 0.5, keeping the tighter box and unioning the sources.
``build_registry`` is the composition root: built fresh per run from the
arm config and the service bundle, so a stateful stage (``track``) cannot
leak one run's frames into the next. The ``tile`` entry is a documented
passthrough whose tile size/overlap configure ``detect``.

Every service is faked and no frame is opened: no network, no real service.
"""
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

A1_CONFIG = REPO / "configs" / "experiments" / "a1_detector.json"
TELEHANDLER_YAML = REPO / "configs" / "discriminators_telehandler.yaml"
MIXER_YAML = REPO / "configs" / "discriminators_mixer.yaml"
FRAME = (2048, 1536)

from experiment.arms.registry import STAGE_PARAMS  # noqa: E402


def _box(cls="person", xyxy=(0, 0, 100, 100), score=0.25, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _ctx(image_size=FRAME, frame_path=Path("frame.jpg")):
    from experiment.stages import FrameContext

    return FrameContext(frame_path, image_size, "A1", 0, None)


class FakeDetector:
    """Injected detector: records calls, returns fixed boxes."""

    def __init__(self, boxes=()):
        self.boxes = list(boxes)
        self.calls = []

    def detect(self, image_path):
        self.calls.append(image_path)
        return list(self.boxes)


def _tile_cropper(frame_path, tile):
    """Injected tile cropper: names the tile, writes nothing."""
    return Path(f"tile_{tile[0]}_{tile[1]}_{tile[2]}_{tile[3]}.jpg")


def _a1_config():
    from run_arm import load_arm_config

    return load_arm_config(A1_CONFIG)[0]


def _config(stages, arm="A1"):
    """A validated config from stage dicts (the wire format)."""
    from experiment.config import validate_arm_config

    return validate_arm_config(
        {"arm": arm, "name": "toy", "seed": 0, "stages": stages})


def _arm_config(stages, arm="A1"):
    """An ArmConfig built directly, bypassing the config schema."""
    from experiment.config import ArmConfig

    return ArmConfig(arm=arm, name="toy", seed=0, stages=list(stages))


def _stage(name, **kwargs):
    from experiment.config import StageConfig

    return StageConfig(stage=name, **kwargs)


# --- fuse: the keep rule ----------------------------------------------------

def test_fuse_rule_all_keeps_every_box():
    from experiment.stages.fuse import make_fuse

    boxes = [
        _box("person", (0, 0, 10, 10), sources=("detect",)),
        _box("telehandler", (100, 100, 200, 200), sources=("find_all",)),
        _box("mixer", (300, 300, 400, 400), sources=()),
    ]

    assert make_fuse("all")(_ctx(), boxes) == boxes


def test_fuse_rule_verified_only_keeps_boxes_with_verify_in_sources():
    from experiment.stages.fuse import make_fuse

    verified = _box("person", (0, 0, 10, 10), sources=("detect", "verify"))
    unverified = _box("person", (100, 100, 110, 110), sources=("detect",))
    bare = _box("person", (200, 200, 210, 210))

    assert make_fuse("verified_only")(
        _ctx(), [unverified, verified, bare]) == [verified]


def test_fuse_rejects_an_unknown_rule():
    from experiment.stages.fuse import make_fuse

    with pytest.raises(ValueError, match="best_of"):
        make_fuse("best_of")


# --- fuse: merging duplicates ----------------------------------------------

def test_fuse_merges_same_class_duplicates_keeping_the_tighter_box():
    from experiment.stages.fuse import make_fuse

    loose = _box("person", (0, 0, 100, 100), 0.6, ("detect",))
    tight = _box("person", (10, 10, 90, 90), 0.9, ("find_all",))
    # IoU = 80*80 / (10000 + 6400 - 6400) = 0.64 >= 0.5

    out = make_fuse("all")(_ctx(), [loose, tight])

    assert out == [
        _box("person", tight.xyxy, tight.score, ("detect", "find_all"))]


def test_fuse_merges_at_exactly_the_iou_threshold():
    from experiment.stages.fuse import make_fuse

    big = _box("person", (0, 0, 10, 10), 0.9, ("detect",))
    half = _box("person", (0, 0, 10, 5), 0.5, ("verify",))  # IoU exactly 0.5

    out = make_fuse("all")(_ctx(), [big, half])

    # The tighter box wins wholesale: geometry, score and class.
    assert out == [_box("person", half.xyxy, half.score,
                        ("detect", "verify"))]


def test_fuse_does_not_merge_below_the_iou_threshold():
    from experiment.stages.fuse import make_fuse

    a = _box("person", (0, 0, 100, 100), sources=("detect",))
    b = _box("person", (0, 0, 50, 50), sources=("find_all",))  # IoU 0.25

    assert make_fuse("all")(_ctx(), [a, b]) == [a, b]


def test_fuse_never_merges_different_classes():
    """Class identity is never changed by a terminal dedupe."""
    from experiment.stages.fuse import make_fuse

    person = _box("person", (0, 0, 10, 10), 0.9, ("detect",))
    telehandler = _box("telehandler", (0, 0, 10, 10), 0.8, ("find_all",))

    assert make_fuse("all")(_ctx(), [person, telehandler]) == [
        person, telehandler]


def test_fuse_keeps_the_earlier_box_on_equal_area():
    from experiment.stages.fuse import make_fuse

    first = _box("person", (0, 0, 10, 10), 0.4, ("detect",))
    second = _box("person", (0, 0, 8, 12.5), 0.9, ("verify",))  # area 100

    out = make_fuse("all")(_ctx(), [first, second])

    assert len(out) == 1
    assert (out[0].xyxy, out[0].score) == (first.xyxy, first.score)
    assert out[0].sources == ("detect", "verify")


def test_fuse_chains_duplicates_into_one_cluster():
    from experiment.stages.fuse import make_fuse

    a = _box("person", (0, 0, 100, 100), sources=("detect",))
    b = _box("person", (10, 10, 90, 90), sources=("tighten",))
    c = _box("person", (20, 20, 80, 80), sources=("verify",))

    out = make_fuse("all")(_ctx(), [a, b, c])

    assert len(out) == 1
    assert out[0].sources == ("detect", "tighten", "verify")


def test_fuse_records_rule_and_merge_counts():
    from experiment.stages.fuse import make_fuse

    ctx = _ctx()
    verified = _box("person", (0, 0, 10, 10), sources=("verify",))
    duplicate = _box("person", (0, 0, 10, 8), sources=("verify", "detect"))
    unverified = _box("person", (500, 500, 510, 510), sources=("detect",))

    out = make_fuse("verified_only")(ctx, [verified, duplicate, unverified])

    assert len(out) == 1
    assert ctx.stage_counts["fuse"] == {"rule_dropped": 1, "merged": 1}


def test_fuse_applies_the_rule_before_merging():
    """A rejected box can never come back through a merge."""
    from experiment.stages.fuse import make_fuse

    ctx = _ctx()
    unverified = _box("person", (0, 0, 100, 100), sources=("detect",))
    verified = _box("person", (10, 10, 90, 90), sources=("verify",))

    out = make_fuse("verified_only")(ctx, [unverified, verified])

    assert out == [verified]
    assert out[0].sources == ("verify",)
    assert ctx.stage_counts["fuse"] == {"rule_dropped": 1, "merged": 0}


def test_fuse_verified_only_drops_a_box_kept_through_a_verify_error():
    """E1 keeps an errored box untagged; verified_only treats it as unverified.

    The terminal rule only keeps evidence the verifier produced - an error
    is not a yes. The loss stays visible through the verify stage's
    ``verify_error`` count, never as a silent drop.
    """
    from experiment.stages.fuse import make_fuse

    errored = _box("person", (0, 0, 10, 10), sources=("detect",))
    verified = _box("person", (100, 100, 110, 110),
                    sources=("detect", "verify"))
    ctx = _ctx()

    out = make_fuse("verified_only")(ctx, [errored, verified])

    assert out == [verified]
    assert ctx.stage_counts["fuse"]["rule_dropped"] == 1


# --- registry: per-run assembly --------------------------------------------

def test_registry_builds_the_a1_dag_in_config_order():
    from experiment.arms.registry import build_registry

    config = _a1_config()
    registry = build_registry(
        config, {"yolo11l": FakeDetector(), "cropper": _tile_cropper})

    assert list(registry) == [stage.stage for stage in config.stages]
    assert all(callable(stage) for stage in registry.values())


def test_registry_rejects_a_stage_it_does_not_implement():
    from experiment.arms.registry import build_registry

    config = _arm_config(
        [_stage("polish"), _stage("fuse", params={"rule": "all"})], arm="A9")

    with pytest.raises(ValueError, match="polish") as exc:
        build_registry(config, {})
    assert "A9" in str(exc.value)


def test_registry_rejects_a_stage_whose_service_is_missing():
    from experiment.arms.registry import build_registry

    with pytest.raises(ValueError, match="yolo11l") as exc:
        build_registry(_a1_config(), None)
    message = str(exc.value)
    assert "detect" in message
    assert "A1" in message


def test_registry_rejects_a_stage_without_a_service_name():
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "detect", "params": {}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])

    with pytest.raises(ValueError, match="service"):
        build_registry(config, {"cropper": _tile_cropper})


def test_registry_rejects_a_non_mapping_bundle():
    from experiment.arms.registry import build_registry

    with pytest.raises(ValueError, match="services"):
        build_registry(_a1_config(), ["yolo11l"])


@pytest.mark.parametrize("tile, overlap, windows", [
    (1024, 0.2, 6),   # the A1 value
    (512, 0.5, 48),   # 8 columns x 6 rows
    (2048, 0.0, 1),   # one window covers the frame
])
def test_registry_builds_detect_with_the_tile_entry_params(
        tile, overlap, windows):
    from experiment.arms.registry import build_registry
    from experiment.stages.tile import tile_windows

    detector = FakeDetector()
    config = _config([
        {"stage": "tile", "params": {"tile": tile, "overlap": overlap}},
        {"stage": "detect", "service": "yolo", "params": {}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    registry = build_registry(
        config, {"yolo": detector, "cropper": _tile_cropper})

    registry["detect"](_ctx(), [])

    assert len(detector.calls) == len(tile_windows(FRAME, tile, overlap))
    assert len(detector.calls) == windows


def test_tile_entry_is_an_explicit_passthrough():
    """A tile is not a Box: the entry carries params, it transforms nothing."""
    from experiment.arms.registry import build_registry

    registry = build_registry(
        _a1_config(), {"yolo11l": FakeDetector(), "cropper": _tile_cropper})
    boxes = [_box()]

    assert registry["tile"](_ctx(), boxes) is boxes


def test_registry_binds_the_fuse_rule_from_the_config():
    from experiment.arms.registry import build_registry

    registry = build_registry(
        _config([{"stage": "fuse", "params": {"rule": "verified_only"}}]), {})
    verified = _box("person", (0, 0, 10, 10), sources=("verify",))
    unverified = _box("person", (100, 100, 110, 110), sources=("detect",))

    assert registry["fuse"](_ctx(), [unverified, verified]) == [verified]


def test_registry_rejects_an_unbound_stage_param_naming_arm_stage_and_key():
    """An arm config is a contract: a typo must not fall back to a default."""
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "nms", "params": {"ioul": 0.4}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ], arm="A9")

    with pytest.raises(ValueError, match="ioul") as exc:
        build_registry(config, {})
    message = str(exc.value)
    assert "A9" in message
    assert "nms" in message
    assert "0.4" in message


def test_registry_binds_the_detect_conf_as_a_score_floor():
    from experiment.arms.registry import build_registry

    detector = FakeDetector([
        _box("person", (0, 0, 10, 10), score=0.9),
        _box("person", (20, 20, 30, 30), score=0.1),
    ])
    config = _config([
        {"stage": "tile", "params": {"tile": 2048, "overlap": 0.0}},
        {"stage": "detect", "service": "yolo", "params": {"conf": 0.25}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    registry = build_registry(
        config, {"yolo": detector, "cropper": _tile_cropper})

    out = registry["detect"](_ctx(), [])

    assert [box.score for box in out] == [0.9]


def test_registry_is_fresh_per_build_so_track_has_no_memory():
    """TrackStage is stateful: a second build must not remember run one."""
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "track", "params": {}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    first = build_registry(config, {})
    first["track"](_ctx(), [_box("person", (0, 0, 10, 10),
                                sources=("detect",))])

    second = build_registry(config, {})

    assert second["track"] is not first["track"]
    assert second["track"](_ctx(), []) == []


def test_registry_rejects_verify_without_specs():
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "verify", "service": "vlm"},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])

    with pytest.raises(ValueError, match="specs") as exc:
        build_registry(config, {"vlm": object()})
    assert "verify" in str(exc.value)


def test_registry_loads_verify_specs_from_the_config_params():
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "verify", "service": "vlm",
         "params": {"specs": {"telehandler": str(TELEHANDLER_YAML)}}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])

    registry = build_registry(config, {"vlm": object()})

    assert callable(registry["verify"])


def test_registry_binds_the_verify_frame_cropper_from_the_bundle():
    """The verify crop is a bundle seam: tests never open a real frame."""
    from experiment.arms.registry import build_registry

    calls = []

    def frame_cropper(frame_path, box, pad):
        calls.append((frame_path, box, pad))
        return "encoded-crop"

    class Verifier:
        def verify_b64(self, image_b64, prompt, keys, text_keys=()):
            return {}

    config = _config([
        {"stage": "verify", "service": "vlm",
         "params": {"specs": {"telehandler": str(TELEHANDLER_YAML)}}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    registry = build_registry(
        config, {"vlm": Verifier(), "frame_cropper": frame_cropper})

    registry["verify"](_ctx(), [_box("telehandler")])

    assert len(calls) == 1
    assert calls[0][0] == Path("frame.jpg")
    assert calls[0][1].cls == "telehandler"


def test_registry_accepts_a_spec_named_in_the_dataset_vocabulary():
    """The mixer yaml says concrete_mixer_truck; canonical boxes say mixer."""
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "verify", "service": "vlm",
         "params": {"specs": {"mixer": str(MIXER_YAML)}}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])

    registry = build_registry(config, {"vlm": object()})

    assert callable(registry["verify"])


def test_registry_rejects_a_spec_for_a_different_class():
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "verify", "service": "vlm",
         "params": {"specs": {"person": str(TELEHANDLER_YAML)}}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])

    with pytest.raises(ValueError, match="person"):
        build_registry(config, {"vlm": object()})


def test_registry_rejects_two_specs_for_the_same_canonical_class():
    from experiment.arms.registry import build_registry

    config = _config([
        {"stage": "verify", "service": "vlm",
         "params": {"specs": {"mixer": str(MIXER_YAML),
                              "concrete_mixer_truck": str(MIXER_YAML)}}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])

    with pytest.raises(ValueError, match="twice"):
        build_registry(config, {"vlm": object()})


# --- the parameter contract never goes stale -------------------------------

def test_stage_params_cover_every_schema_stage():
    from experiment.config import STAGES

    assert set(STAGE_PARAMS) == set(STAGES)


@pytest.mark.parametrize("stage", sorted(STAGE_PARAMS))
def test_every_implemented_stage_rejects_an_unknown_param(stage):
    from experiment.arms.registry import build_registry

    stages = [{"stage": stage, "params": {"not_a_param": 1}}]
    if stage != "fuse":
        stages.append({"stage": "fuse", "params": {"rule": "all"}})
    config = _config(stages, arm="A9")

    with pytest.raises(ValueError, match="not_a_param") as exc:
        build_registry(config, {})
    assert stage in str(exc.value)
