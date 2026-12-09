"""tile and nms stages (Task 3.1).

Written first (TDD RED): ``experiment.stages.tile`` and
``experiment.stages.nms`` did not exist when this file was written.

``tile`` is a pure geometry helper, not a Stage callable: the Stage
contract is (ctx, boxes) -> boxes over frame coordinates, and a tile is not
a Box (Box.cls is one of the three canonical classes only). ``detect``
(Task 3.2) consumes ``tile_windows`` and maps each tile's detections back
with ``tile_to_frame``; the registry wiring (Task 3.5) uses those real
semantics. Every converted box is clamped to the frame (plan Section 8.1:
boxes always inside image bounds after every stage).

``nms`` is a real stage: class-wise greedy suppression built on
``vlm.nms``, with the IoU threshold bound by ``make_nms`` because the Stage
signature carries no parameters.
"""
import random
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

FRAME = (2048, 1536)
CLASSES = ("person", "telehandler", "mixer")
PROPERTY_SEED = 20261209
PROPERTY_SETS = 100
THRESHOLD = 0.5


# --- the shared stage types ------------------------------------------------

def test_run_arm_reexports_the_shared_stage_types():
    """The CLI is not the import source; it re-exports for old callers."""
    import run_arm
    from experiment.stages import Box, FrameContext, Stage

    assert run_arm.Box is Box
    assert run_arm.FrameContext is FrameContext
    assert run_arm.Stage is Stage


# --- tile: window plan -----------------------------------------------------

def test_2048x1536_tile_1024_overlap_0_2_yields_six_windows():
    from experiment.stages.tile import tile_windows

    windows = tile_windows(FRAME, 1024, 0.2)

    # vlm.tiles steps by max(1, int(1024 * (1 - 0.2))) = 819:
    #   x starts 0, 819, 1638 -> 3 columns (2457 is past 2048)
    #   y starts 0, 819      -> 2 rows    (1638 is past 1536)
    # 3 * 2 = 6 windows; the last row/column is clamped to the frame.
    assert windows == [
        (0, 0, 1024, 1024),
        (819, 0, 1843, 1024),
        (1638, 0, 2048, 1024),
        (0, 819, 1024, 1536),
        (819, 819, 1843, 1536),
        (1638, 819, 2048, 1536),
    ]


@pytest.mark.parametrize("image_size, size, overlap", [
    ((2048, 1536), 1024, 0.2),
    ((640, 480), 1024, 0.2),      # tile larger than the frame
    ((3000, 1000), 512, 0.5),
    ((1, 1), 1024, 0.0),
])
def test_every_window_lies_inside_the_frame(image_size, size, overlap):
    from experiment.stages.tile import tile_windows

    width, height = image_size
    for x0, y0, x1, y1 in tile_windows(image_size, size, overlap):
        assert 0 <= x0 < x1 <= width
        assert 0 <= y0 < y1 <= height


def test_windows_cover_every_pixel():
    """Detect sees each pixel through at least one tile: no blind spots."""
    from experiment.stages.tile import tile_windows

    width, height = 17, 11
    covered = set()
    for x0, y0, x1, y1 in tile_windows((width, height), 5, 0.4):
        covered.update((x, y) for x in range(x0, x1)
                       for y in range(y0, y1))

    assert covered == {(x, y) for x in range(width) for y in range(height)}


@pytest.mark.parametrize("image_size, size, overlap", [
    ((0, 10), 4, 0.2),
    ((10, 10), 0, 0.2),
    ((10, 10), 4, 1.0),
    ((10, 10), 4, -0.1),
])
def test_tile_windows_rejects_invalid_parameters(
        image_size, size, overlap):
    from experiment.stages.tile import tile_windows

    with pytest.raises(ValueError):
        tile_windows(image_size, size, overlap)


# --- tile: frame-coordinate conversion -------------------------------------

@pytest.mark.parametrize("tile, local", [
    ((0, 0, 1024, 1024), (10, 20, 100, 200)),
    ((819, 819, 1843, 1536), (0, 0, 1024, 717)),
    ((1638, 0, 2048, 1024), (0, 0, 410, 1024)),
])
def test_tile_to_frame_round_trips_exactly(tile, local):
    from experiment.stages.tile import frame_to_tile, tile_to_frame

    framed = tile_to_frame(local, tile, FRAME)

    assert framed == (tile[0] + local[0], tile[1] + local[1],
                      tile[0] + local[2], tile[1] + local[3])
    assert frame_to_tile(framed, tile) == local


def test_tile_to_frame_clamps_to_the_frame():
    from experiment.stages.tile import tile_to_frame

    assert tile_to_frame(
        (-40, -40, 5000, 5000), (100, 100, 900, 700), FRAME
    ) == (60, 60, 2048, 1536)


# --- nms ------------------------------------------------------------------

def _box(cls, xyxy, score, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _iou(a, b):
    """Independent oracle for the property test: not the implementation."""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (area_a + area_b - inter)


@pytest.mark.parametrize("low_first", [False, True])
def test_class_wise_nms_keeps_the_highest_score(low_first):
    from experiment.stages.nms import nms_boxes

    high = _box("person", (0.0, 0.0, 10.0, 10.0), 0.9)
    low = _box("person", (1.0, 1.0, 9.0, 9.0), 0.4)
    boxes = [low, high] if low_first else [high, low]

    assert nms_boxes(boxes) == [high]


def test_nms_never_suppresses_across_classes():
    from experiment.stages.nms import nms_boxes

    boxes = [_box(cls, (0.0, 0.0, 10.0, 10.0), score)
             for cls, score in zip(CLASSES, (0.9, 0.5, 0.1))]

    assert nms_boxes(boxes) == boxes


def test_nms_keeps_boxes_that_do_not_overlap():
    from experiment.stages.nms import nms_boxes

    a = _box("person", (0.0, 0.0, 10.0, 10.0), 0.9)
    b = _box("person", (100.0, 100.0, 110.0, 110.0), 0.1)

    assert nms_boxes([b, a]) == [a, b]  # highest score first


def test_nms_of_nothing_is_nothing():
    from experiment.stages.nms import nms_boxes

    assert nms_boxes([]) == []


def test_nms_suppresses_at_the_threshold_like_vlm_nms():
    """vlm.nms keeps a box only when IoU < thr: a pair at 0.5 goes."""
    from experiment.stages.nms import nms_boxes

    high = _box("person", (0.0, 0.0, 10.0, 10.0), 0.9)
    low = _box("person", (0.0, 0.0, 10.0, 5.0), 0.8)  # IoU exactly 0.5

    assert nms_boxes([high, low], THRESHOLD) == [high]


def test_make_nms_binds_the_config_threshold():
    from experiment.stages import FrameContext
    from experiment.stages.nms import make_nms

    ctx = FrameContext(Path("frame.jpg"), FRAME, "A1", 0, None)
    high = _box("person", (0.0, 0.0, 10.0, 10.0), 0.9)
    low = _box("person", (0.0, 0.0, 10.0, 5.0), 0.8)  # IoU exactly 0.5
    pair = [high, low]

    assert make_nms(0.9)(ctx, pair) == [high, low]
    assert make_nms(0.4)(ctx, pair) == [high]


@pytest.mark.parametrize("threshold", [0.0, -0.1, 1.5])
def test_nms_rejects_a_threshold_outside_0_1(threshold):
    from experiment.stages.nms import nms_boxes

    with pytest.raises(ValueError, match="iou_threshold"):
        nms_boxes([], threshold)


# --- nms: property over 100 random sets ------------------------------------

def _random_boxes(rng):
    """One clustered set: uniform boxes over a big frame rarely overlap."""
    boxes = []
    for _ in range(rng.randint(1, 30)):
        center_x = rng.uniform(0.0, 400.0)
        center_y = rng.uniform(0.0, 300.0)
        width = rng.uniform(5.0, 200.0)
        height = rng.uniform(5.0, 200.0)
        x1 = max(0.0, center_x - width / 2)
        y1 = max(0.0, center_y - height / 2)
        boxes.append(_box(
            rng.choice(CLASSES), (x1, y1, x1 + width, y1 + height),
            rng.random()))
    return boxes


def test_nms_property_over_100_random_sets():
    from experiment.stages.nms import nms_boxes

    rng = random.Random(PROPERTY_SEED)
    suppressed = 0
    for _ in range(PROPERTY_SETS):
        boxes = _random_boxes(rng)
        kept = nms_boxes(boxes, THRESHOLD)
        kept_ids = {id(box) for box in kept}

        assert nms_boxes(boxes, THRESHOLD) == kept  # deterministic
        assert all(box in boxes for box in kept)    # nothing invented
        # No two kept boxes of one class overlap above the threshold.
        for index, a in enumerate(kept):
            for b in kept[index + 1:]:
                if a.cls == b.cls:
                    assert _iou(a.xyxy, b.xyxy) <= THRESHOLD
        # The best box of each class is never lost.
        for cls in {box.cls for box in boxes}:
            best = max(box.score for box in boxes if box.cls == cls)
            assert any(box.cls == cls and box.score == best
                       for box in kept)
        # Greedy NMS guarantees each dropped box overlaps a kept box with
        # a score >= its own. The converse ("no kept box overlaps a
        # dropped box with a higher score") does NOT hold: a dropped box
        # can bridge two kept ones that do not overlap each other.
        for dropped in boxes:
            if id(dropped) in kept_ids:
                continue
            suppressed += 1
            winners = [box for box in kept
                       if box.cls == dropped.cls
                       and _iou(dropped.xyxy, box.xyxy) >= THRESHOLD]
            assert winners, "a dropped box must overlap a kept box"
            assert max(box.score for box in winners) >= dropped.score
    # The generated sets really do exercise suppression.
    assert suppressed > 0
