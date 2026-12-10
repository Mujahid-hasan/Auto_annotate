"""detect and tighten stages (Task 3.2).

Written first (TDD RED): ``experiment.stages.detect`` and
``experiment.stages.tighten`` did not exist when this file was written.

``detect`` consumes the tile geometry helper: one detector call per window
from ``tile_windows``, each tile-local box mapped back with
``tile_to_frame`` (so it is clamped to the frame), zero-area boxes dropped,
and the detector's class/score/sources kept. ``tighten`` applies an
injected SAM3-like client per box: a success replaces the box and tags the
source, a failure keeps the ORIGINAL box and records ``tighten_failed`` in
the stage counts - a box is never dropped silently.

The clients are fakes: no service, no network, and the cropper is injected
too, so no image file is ever written.
"""
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

FRAME = (2048, 1536)
TILE_SIZE = 1024
OVERLAP = 0.2
CLASSES = ("person", "telehandler", "mixer")

# The six FRAME windows at TILE_SIZE/OVERLAP, top-left first (Task 3.1).
TILE_ORIGINS = [
    (0, 0), (819, 0), (1638, 0),
    (0, 819), (819, 819), (1638, 819),
]


def _box(cls, xyxy, score=0.5, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _ctx(image_size=FRAME):
    from experiment.stages import FrameContext

    return FrameContext(Path("frame.jpg"), image_size, "A1", 0, None)


class FakeCropper:
    """Injected cropper: writes nothing, one distinct path per tile."""

    def __init__(self):
        self.calls = []

    def __call__(self, frame_path, tile):
        self.calls.append((frame_path, tile))
        return Path(f"tile-{len(self.calls)}.jpg")


class FakeDetector:
    """Injected detector: fixed boxes per image path, calls recorded."""

    def __init__(self, boxes_by_path=None, boxes=()):
        self.boxes_by_path = dict(boxes_by_path or {})
        self.default = list(boxes)
        self.calls = []

    def detect(self, image_path):
        self.calls.append(image_path)
        return list(self.boxes_by_path.get(image_path, self.default))


class FakeTightener:
    """Injected SAM3-like client: per-box refinements or failures."""

    def __init__(self, refining=None, failing=()):
        self.refining = dict(refining or {})  # call index -> returned Box
        self.failing = set(failing)           # call indexes that raise
        self.calls = []

    def tighten(self, image_path, box, cls):
        index = len(self.calls)
        self.calls.append((image_path, box, cls))
        if index in self.failing:
            raise RuntimeError("sam3 unavailable")
        return self.refining.get(index, box)


class FakeClock:
    """Injected monotonic clock: every read advances by ``step`` seconds."""

    def __init__(self, step=0.25):
        self.mono = 100.0
        self.step = step

    def monotonic(self):
        self.mono += self.step
        return self.mono


# --- detect: one detector call per tile ------------------------------------

def test_detect_runs_once_per_tile_and_merges_their_boxes():
    from experiment.stages.detect import make_detect
    from experiment.stages.tile import tile_windows

    cropper = FakeCropper()
    detector = FakeDetector(boxes=[_box("person", (0, 0, 10, 20))])

    boxes = make_detect(
        detector, cropper, tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), [])

    assert detector.calls == [Path(f"tile-{i}.jpg") for i in range(1, 7)]
    assert cropper.calls == [
        (Path("frame.jpg"), tile)
        for tile in tile_windows(FRAME, TILE_SIZE, OVERLAP)]
    assert [box.xyxy for box in boxes] == [
        (x, y, x + 10, y + 20) for x, y in TILE_ORIGINS]


def test_detect_maps_a_tile_box_into_frame_coordinates():
    from experiment.stages.detect import make_detect

    # tile-2 is the (819, 0) window: the mapping is an exact translation.
    detector = FakeDetector(
        {Path("tile-2.jpg"): [_box("mixer", (10, 20, 100, 200))]})

    boxes = make_detect(
        detector, FakeCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), [])

    assert [(box.cls, box.xyxy) for box in boxes] == [
        ("mixer", (829, 20, 919, 200))]


def test_detect_clamps_a_tile_box_to_the_frame():
    from experiment.stages.detect import make_detect

    # tile-6 is the bottom-right window (1638, 819, 2048, 1536).
    detector = FakeDetector(
        {Path("tile-6.jpg"): [_box("person", (0, 0, 500, 900))]})

    boxes = make_detect(
        detector, FakeCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), [])

    assert [box.xyxy for box in boxes] == [(1638, 819, 2048, 1536)]


@pytest.mark.parametrize("degenerate", [
    (10, 10, 10, 20),      # zero width
    (10, 10, 20, 10),      # zero height
])
def test_detect_drops_zero_area_boxes(degenerate):
    from experiment.stages.detect import make_detect

    detector = FakeDetector(boxes=[
        _box("person", degenerate),
        _box("person", (0, 0, 10, 10)),
    ])

    boxes = make_detect(
        detector, FakeCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), [])

    assert len(boxes) == 6  # exactly the real box of each tile survives
    assert [box.xyxy for box in boxes] == [
        (x, y, x + 10, y + 10) for x, y in TILE_ORIGINS]


def test_detect_drops_a_box_clamped_away_at_the_frame_edge():
    """Tile 1 starts at the origin: a negative box clamps to zero area."""
    from experiment.stages.detect import make_detect

    detector = FakeDetector(
        {Path("tile-1.jpg"): [_box("person", (-50, -50, -10, -10))]})

    assert make_detect(
        detector, FakeCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), []) == []


def test_detect_keeps_the_detector_class_score_and_sources():
    from experiment.stages.detect import make_detect

    detector = FakeDetector(boxes=[
        _box("telehandler", (1, 2, 30, 40), 0.75, ("detect",))])

    box = make_detect(
        detector, FakeCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), [])[0]

    assert (box.cls, box.score, box.sources) == (
        "telehandler", 0.75, ("detect",))


def test_detect_of_nothing_is_nothing():
    from experiment.stages.detect import make_detect

    detector = FakeDetector()

    assert make_detect(
        detector, FakeCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(_ctx(), []) == []
    assert len(detector.calls) == 6  # every tile still ran


# --- detect: conf is a score floor on the detector's boxes ------------------

def _one_tile_ctx():
    """A frame one tile covers, so each detector box is emitted once."""
    return _ctx()


ONE_TILE = dict(tile_size=2048, overlap=0.0)


def test_detect_keeps_boxes_at_or_above_conf():
    from experiment.stages.detect import make_detect

    detector = FakeDetector(boxes=[
        _box("person", (0, 0, 10, 10), 0.25),    # exactly conf: kept
        _box("person", (20, 20, 30, 30), 0.24),  # below conf: dropped
        _box("person", (40, 40, 50, 50), 0.9),
    ])

    boxes = make_detect(
        detector, FakeCropper(), conf=0.25, **ONE_TILE)(_one_tile_ctx(), [])

    assert [box.score for box in boxes] == [0.25, 0.9]


def test_detect_without_conf_keeps_every_box():
    """The default is 0: the service's own threshold is the only one."""
    from experiment.stages.detect import make_detect

    detector = FakeDetector(boxes=[
        _box("person", (0, 0, 10, 10), 0.01),
        _box("person", (20, 20, 30, 30), 0.9),
    ])

    boxes = make_detect(
        detector, FakeCropper(), **ONE_TILE)(_one_tile_ctx(), [])

    assert len(boxes) == 2


def test_detect_counts_boxes_below_conf():
    from experiment.stages.detect import make_detect

    detector = FakeDetector(boxes=[
        _box("person", (0, 0, 10, 10), 0.1),
        _box("person", (20, 20, 30, 30), 0.9),
    ])
    ctx = _one_tile_ctx()

    make_detect(detector, FakeCropper(), conf=0.25, **ONE_TILE)(ctx, [])

    assert ctx.stage_counts["detect"] == {"below_conf": 1}


@pytest.mark.parametrize("bad", [-0.1, 1.5, True, "0.3"])
def test_detect_rejects_a_bad_conf(bad):
    from experiment.stages.detect import make_detect

    with pytest.raises(ValueError, match="conf"):
        make_detect(FakeDetector(), FakeCropper(), conf=bad, **ONE_TILE)


# --- tighten: per box, with failure accounting ------------------------------

def test_tighten_applies_the_client_to_every_box():
    from experiment.stages.tighten import make_tighten

    tightener = FakeTightener()
    boxes = [
        _box("person", (0, 0, 100, 100), 0.9),
        _box("mixer", (10, 10, 50, 50), 0.5),
    ]

    out = make_tighten(tightener)(_ctx(), boxes)

    assert [(box.cls, box.xyxy, box.score) for box in out] == [
        (box.cls, box.xyxy, box.score) for box in boxes]
    assert [box.sources for box in out] == [("tighten",), ("tighten",)]
    assert tightener.calls == [
        (Path("frame.jpg"), boxes[0], "person"),
        (Path("frame.jpg"), boxes[1], "mixer"),
    ]


def test_tighten_success_replaces_the_box_and_tags_the_source():
    from experiment.stages.tighten import make_tighten

    original = _box("person", (0, 0, 100, 100), 0.4, ("detect",))
    refined = _box("person", (10, 10, 90, 90), 0.8)
    ctx = _ctx()

    out = make_tighten(FakeTightener(refining={0: refined}))(ctx, [original])

    assert out == [
        _box("person", (10, 10, 90, 90), 0.8, ("detect", "tighten"))]
    assert ctx.stage_counts["tighten"]["tighten_failed"] == 0


def test_tighten_keeps_the_original_class():
    """The class was the prompt: a client answer never changes identity."""
    from experiment.stages.tighten import make_tighten

    original = _box("person", (0, 0, 100, 100), 0.4)
    refined = _box("mixer", (10, 10, 90, 90), 0.8)

    out = make_tighten(FakeTightener(refining={0: refined}))(
        _ctx(), [original])

    assert out[0].cls == "person"


def test_tighten_clamps_the_result_to_the_frame():
    from experiment.stages.tighten import make_tighten

    original = _box("person", (0, 0, 2048, 1536), 0.4)
    overshoot = _box("person", (-10, -10, 5000, 5000), 0.9)

    out = make_tighten(FakeTightener(refining={0: overshoot}))(
        _ctx(), [original])

    assert out[0].xyxy == (0, 0, 2048, 1536)


def test_tighten_failure_keeps_the_original_box_and_counts_it():
    from experiment.stages.tighten import make_tighten

    original = _box("person", (0, 0, 100, 100), 0.4, ("detect",))
    ctx = _ctx()

    out = make_tighten(FakeTightener(failing={0}))(ctx, [original])

    assert out == [original]
    assert ctx.stage_counts["tighten"]["tighten_failed"] == 1


def test_tighten_continues_after_one_failure():
    from experiment.stages.tighten import make_tighten

    originals = [
        _box("person", (0, 0, 100, 100)),
        _box("person", (100, 100, 200, 200)),
    ]
    refined = _box("person", (110, 110, 190, 190), 0.9)
    ctx = _ctx()

    out = make_tighten(
        FakeTightener(refining={1: refined}, failing={0}))(ctx, originals)

    assert out[0] == originals[0]
    assert out[1] == _box(
        "person", (110, 110, 190, 190), 0.9, ("tighten",))
    assert ctx.stage_counts["tighten"]["tighten_failed"] == 1


def test_tighten_never_drops_a_box():
    from experiment.stages.tighten import make_tighten

    originals = [
        _box(cls, (i, i, i + 10, i + 10))
        for i, cls in enumerate(CLASSES)]

    out = make_tighten(FakeTightener(failing={0, 2}))(_ctx(), originals)

    assert len(out) == len(originals)
    assert [box.cls for box in out] == [box.cls for box in originals]


def test_tighten_does_not_swallow_interrupts():
    from experiment.stages.tighten import make_tighten

    class Interrupting:
        def tighten(self, image_path, box, cls):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        make_tighten(Interrupting())(_ctx(), [_box("person", (0, 0, 1, 1))])


# --- the counts channel: recorded exactly as the schema expects -------------

def test_tighten_failed_is_recorded_in_the_prediction_stages_map():
    from experiment.config import validate_arm_config
    from experiment.record import validate_prediction
    from experiment.stages.tighten import make_tighten
    from run_arm import box_to_record, run_frame

    stages = validate_arm_config({
        "arm": "A2", "name": "toy_tighten", "seed": 0,
        "stages": [
            {"stage": "detect"}, {"stage": "tighten"}, {"stage": "fuse"}],
    }).stages
    originals = [
        _box("person", (0, 0, 100, 100)),
        _box("person", (100, 100, 200, 200)),
    ]
    registry = {
        "detect": lambda ctx, boxes: originals,
        "tighten": make_tighten(FakeTightener(failing={0})),
        "fuse": lambda ctx, boxes: boxes,
    }

    boxes, timing, counts = run_frame(
        _ctx(), stages, registry, FakeClock())

    assert counts["detect"] == {"in": 0, "out": 2}
    assert counts["tighten"] == {
        "in": 2, "out": 2, "tighten_failed": 1}
    assert counts["fuse"] == {"in": 2, "out": 2}  # no count pollution
    validate_prediction({
        "frame": "frame.jpg", "arm": "A2", "seed": 0,
        "boxes": [box_to_record(box) for box in boxes],
        "timing_ms": timing, "stages": counts,
    })


def test_stage_counts_are_per_context():
    """A mutable default would leak counts across frames."""
    first, second = _ctx(), _ctx()

    first.stage_counts["tighten"] = {"tighten_failed": 1}

    assert second.stage_counts == {}
