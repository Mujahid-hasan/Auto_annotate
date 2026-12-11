"""find_all and track stages (Task 3.4).

Written first (TDD RED): ``experiment.stages.find_all`` and
``experiment.stages.track`` did not exist when this file was written.

``find_all`` is the SAM3 concept auditor: it asks the injected client for one
concept per config entry, maps the reply's boxes from the concept text to the
arm's canonical class (the mapping is injected config data, never class
knowledge copied into the stage), drops boxes already covered by an existing
box (any class - see the stage docstring), tags ``find_all`` and caps the new
boxes at ``max_new``. The client's score is kept as-is.

``track`` propagates boxes from one frame to the next: it holds the previous
frame's boxes in the stage object (one instance per run, ``reset()`` clears
it), associates them with the current frame's boxes by class + IoU, and
appends the unmatched ones - optionally warped into the current frame by an
injected warp (the default ECC warp needs cv2 and is skipped without it).
A box's class is never changed.

Every service and image is faked: no network, no frame is ever opened.
"""
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

FRAME = (2048, 1536)


def _box(cls="telehandler", xyxy=(0, 0, 100, 100), score=0.5, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _ctx(image_size=FRAME, frame_path=Path("frame.jpg")):
    from experiment.stages import FrameContext

    return FrameContext(frame_path, image_size, "A1", 0, None)


class FakeFinder:
    """Injected SAM3-like finder: per-concept boxes or raised errors."""

    def __init__(self, found=None, errors=None):
        self.found = dict(found or {})    # concept -> list[Box]
        self.errors = dict(errors or {})  # concept -> exception
        self.calls = []

    def find_all(self, image_path, concept, min_score=0.0):
        self.calls.append((image_path, concept))
        if concept in self.errors:
            raise self.errors[concept]
        return list(self.found.get(concept, []))


class FakeWarper:
    """Injected frame warper: one fixed affine (or None), calls recorded."""

    def __init__(self, affine=None, cc=1.0):
        self.affine = affine
        self.cc = cc
        self.calls = []

    def __call__(self, previous_path, current_path):
        from experiment.stages.track import Warp

        self.calls.append((previous_path, current_path))
        if self.affine is None:
            return None
        return Warp(self.affine, self.cc)


SHIFT_100 = (1.0, 0.0, 100.0, 0.0, 1.0, 0.0)


# --- find_all: concept search added to the frame's boxes ---------------------

def test_find_all_appends_concept_boxes_with_the_canonical_class():
    from experiment.stages.find_all import make_find_all

    existing = [_box("person", (0, 0, 10, 10))]
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (100, 100, 200, 200), 0.8)]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), existing)

    assert out == existing + [
        _box("telehandler", (100, 100, 200, 200), 0.8, ("find_all",))]


def test_find_all_keeps_the_sam3_score():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 10, 10), 0.37)]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), [])

    assert out[0].score == 0.37


def test_find_all_tags_find_all_without_duplicating_it():
    from experiment.stages.find_all import make_find_all

    # The SAM3 client already tags its boxes ("find_all",): keep one tag.
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 10, 10),
                              sources=("find_all",))]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), [])

    assert out[0].sources == ("find_all",)


def test_find_all_maps_by_the_requested_concept_not_the_reply_class():
    """The client's Box.cls is the concept text verbatim; the stage maps."""
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder(
        {"telehandler": [_box("SAM3 free text", (0, 0, 10, 10))]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), [])

    assert [box.cls for box in out] == ["telehandler"]


def test_find_all_queries_every_concept_on_the_frame_in_config_order():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder()

    make_find_all(
        finder, {"worker": "person", "telehandler": "telehandler"},
        max_new=5)(_ctx(), [])

    assert finder.calls == [
        (Path("frame.jpg"), "worker"),
        (Path("frame.jpg"), "telehandler"),
    ]


def test_find_all_leaves_the_existing_boxes_untouched():
    from experiment.stages.find_all import make_find_all

    existing = [_box("person", (0, 0, 10, 10), 0.4, ("detect",))]
    snapshot = list(existing)
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (100, 100, 200, 200))]})

    make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), existing)

    assert existing == snapshot


# --- find_all: coverage dedupe ---------------------------------------------

def test_find_all_skips_a_box_covered_by_an_existing_box():
    from experiment.stages.find_all import make_find_all

    existing = [_box("telehandler", (0, 0, 100, 100))]
    # IoU with the existing box is exactly 0.5: at the threshold, covered.
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 50, 100))]})
    ctx = _ctx()

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(ctx, existing)

    assert out == existing
    assert ctx.stage_counts["find_all"]["duplicates"] == 1


def test_find_all_skips_a_box_covered_by_another_class():
    """Coverage is any-class: an overlapping box is the same object,
    already annotated under some label - adding it again would double
    count it."""
    from experiment.stages.find_all import make_find_all

    existing = [_box("person", (0, 0, 100, 100))]
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 100, 100))]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), existing)

    assert out == existing


def test_find_all_keeps_a_box_below_the_duplicate_iou():
    from experiment.stages.find_all import make_find_all

    existing = [_box("telehandler", (0, 0, 100, 100))]
    # IoU 0.49: below the coverage threshold, so a genuinely new box.
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 49, 100))]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(_ctx(), existing)

    assert len(out) == 2


def test_find_all_dedupes_new_boxes_against_each_other():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder({
        "telehandler": [_box("telehandler", (0, 0, 100, 100), 0.9)],
        "boom lift": [_box("boom lift", (0, 0, 100, 100), 0.5)],
    })
    ctx = _ctx()

    out = make_find_all(
        finder,
        {"telehandler": "telehandler", "boom lift": "telehandler"},
        max_new=5)(ctx, [])

    assert [box.score for box in out] == [0.9]
    assert ctx.stage_counts["find_all"]["duplicates"] == 1


# --- find_all: the cap ------------------------------------------------------

def test_find_all_caps_new_boxes_at_max_new():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder({"telehandler": [
        _box("telehandler", (0, 0, 10, 10)),
        _box("telehandler", (20, 20, 30, 30)),
        _box("telehandler", (40, 40, 50, 50)),
    ]})
    ctx = _ctx()

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=2)(ctx, [])

    assert len(out) == 2
    assert ctx.stage_counts["find_all"]["capped"] == 1


def test_find_all_caps_to_the_highest_scores():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder({"telehandler": [
        _box("telehandler", (0, 0, 10, 10), 0.2),
        _box("telehandler", (20, 20, 30, 30), 0.9),
        _box("telehandler", (40, 40, 50, 50), 0.5),
    ]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=2)(_ctx(), [])

    assert [box.score for box in out] == [0.9, 0.5]


def test_find_all_with_max_new_zero_adds_nothing():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 10, 10))]})
    ctx = _ctx()

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=0)(ctx, [])

    assert out == []
    assert ctx.stage_counts["find_all"]["capped"] == 1
    assert ctx.stage_counts["find_all"]["added"] == 0


def test_find_all_the_cap_counts_new_boxes_only():
    """max_new caps what the auditor ADDS, never the incoming boxes."""
    from experiment.stages.find_all import make_find_all

    existing = [
        _box("person", (0, 0, 10, 10)),
        _box("mixer", (100, 0, 110, 10)),
    ]
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (500, 500, 510, 510))]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=1)(_ctx(), existing)

    assert len(out) == 3


# --- find_all: the min_score floor -----------------------------------------

def test_find_all_min_score_filters_before_the_cap():
    """A below-floor box never reaches the cap: its slot stays available."""
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder({"telehandler": [
        _box("telehandler", (0, 0, 10, 10), 0.2),
        _box("telehandler", (20, 20, 30, 30), 0.9),
    ]})
    ctx = _ctx()

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=1,
        min_score=0.85)(ctx, [])

    assert [box.score for box in out] == [0.9]
    assert ctx.stage_counts["find_all"]["candidates"] == 2
    assert ctx.stage_counts["find_all"]["below_min_score"] == 1
    assert ctx.stage_counts["find_all"]["capped"] == 0


def test_find_all_min_score_filters_before_dedupe():
    """A below-floor box is gone before coverage is checked."""
    from experiment.stages.find_all import make_find_all

    existing = [_box("telehandler", (0, 0, 100, 100))]
    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 100, 100), 0.2)]})
    ctx = _ctx()

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5,
        min_score=0.85)(ctx, existing)

    assert out == existing
    assert ctx.stage_counts["find_all"]["duplicates"] == 0


@pytest.mark.parametrize("floor", [None, 0.0])
def test_find_all_min_score_default_keeps_every_candidate(floor):
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder({"telehandler": [
        _box("telehandler", (0, 0, 10, 10), 0.0),
        _box("telehandler", (20, 20, 30, 30), 0.5),
    ]})
    kwargs = {} if floor is None else {"min_score": floor}

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5,
        **kwargs)(_ctx(), [])

    assert [box.score for box in out] == [0.5, 0.0]


def test_find_all_min_score_keeps_a_box_at_the_floor():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 10, 10), 0.85)]})

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5,
        min_score=0.85)(_ctx(), [])

    assert len(out) == 1


@pytest.mark.parametrize("bad", [-0.1, 1.1, True, "0.85", float("nan")])
def test_find_all_rejects_a_bad_min_score(bad):
    from experiment.stages.find_all import make_find_all

    with pytest.raises(ValueError, match="min_score"):
        make_find_all(FakeFinder(), {"telehandler": "telehandler"},
                      max_new=1, min_score=bad)


# --- find_all: failures and counts ------------------------------------------

def test_find_all_counts_a_service_error_and_keeps_searching():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder(
        {"telehandler": [_box("telehandler", (0, 0, 10, 10))]},
        errors={"person": ConnectionError("sam3 down")})
    existing = [_box("mixer", (500, 500, 600, 600))]
    ctx = _ctx()

    out = make_find_all(
        finder, {"person": "person", "telehandler": "telehandler"},
        max_new=5)(ctx, existing)

    assert out == existing + [
        _box("telehandler", (0, 0, 10, 10), 0.5, ("find_all",))]
    assert ctx.stage_counts["find_all"]["find_all_error"] == 1
    assert ctx.stage_counts["find_all"]["added"] == 1


def test_find_all_does_not_swallow_interrupts():
    from experiment.stages.find_all import make_find_all

    class Interrupting:
        def find_all(self, image_path, concept, min_score=0.0):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        make_find_all(
            Interrupting(), {"telehandler": "telehandler"},
            max_new=1)(_ctx(), [])


def test_find_all_clamps_to_the_frame_and_drops_zero_area():
    from experiment.stages.find_all import make_find_all

    finder = FakeFinder({"telehandler": [
        _box("telehandler", (-10, -10, 5000, 5000)),
        _box("telehandler", (3000, 3000, 3100, 3100)),  # clamps to zero
    ]})
    ctx = _ctx()

    out = make_find_all(
        finder, {"telehandler": "telehandler"}, max_new=5)(ctx, [])

    assert [box.xyxy for box in out] == [(0, 0, 2048, 1536)]
    assert ctx.stage_counts["find_all"]["invalid"] == 1


def test_find_all_counts_exist_with_no_boxes():
    from experiment.stages.find_all import make_find_all

    ctx = _ctx()

    make_find_all(
        FakeFinder(), {"telehandler": "telehandler"}, max_new=1)(ctx, [])

    assert ctx.stage_counts["find_all"] == {
        "candidates": 0, "below_min_score": 0, "duplicates": 0, "added": 0,
        "capped": 0, "invalid": 0, "find_all_error": 0}


@pytest.mark.parametrize("bad", [-1, True, 1.5, "2"])
def test_find_all_rejects_a_bad_max_new(bad):
    from experiment.stages.find_all import make_find_all

    with pytest.raises(ValueError, match="max_new"):
        make_find_all(FakeFinder(), {"telehandler": "telehandler"},
                      max_new=bad)


@pytest.mark.parametrize("concepts", [
    {}, {"telehandler": ""}, {"": "telehandler"}, {"telehandler": 3},
])
def test_find_all_rejects_bad_concepts(concepts):
    from experiment.stages.find_all import make_find_all

    with pytest.raises(ValueError, match="concept"):
        make_find_all(FakeFinder(), concepts, max_new=1)


# --- track: association and propagation ------------------------------------

def test_track_propagates_an_unmatched_previous_box():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    first = _box("telehandler", (10, 10, 110, 110), 0.7, ("detect",))

    assert stage(_ctx(), [first]) == [first]  # nothing to propagate yet
    assert stage(_ctx(), []) == [
        _box("telehandler", (10, 10, 110, 110), 0.7, ("detect", "track"))]


def test_track_does_not_propagate_a_matched_box():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    current = _box("telehandler", (0, 0, 60, 100))  # IoU 0.6

    assert stage(_ctx(), [current]) == [current]


def test_track_associates_at_exactly_the_iou_threshold():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    current = _box("telehandler", (0, 0, 30, 100))  # IoU exactly 0.3

    assert stage(_ctx(), [current]) == [current]


def test_track_does_not_associate_below_the_iou_threshold():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    current = _box("telehandler", (0, 0, 29, 100))  # IoU 0.29

    assert len(stage(_ctx(), [current])) == 2


def test_track_does_not_associate_across_classes():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    current = _box("person", (0, 0, 100, 100))

    out = stage(_ctx(), [current])

    assert out == [
        current, _box("telehandler", (0, 0, 100, 100), 0.5, ("track",))]


def test_track_matches_one_to_one_by_best_iou():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [
        _box("telehandler", (0, 0, 100, 100)),
        _box("telehandler", (0, 0, 90, 90)),
    ])
    current = _box("telehandler", (0, 0, 95, 95))

    out = stage(_ctx(), [current])

    assert out[0] == current
    assert len(out) == 2  # only the best previous box was consumed


def test_track_propagates_only_one_frame():
    """A propagated box is never re-propagated: the next frame re-anchors."""
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])

    assert len(stage(_ctx(), [])) == 1
    assert stage(_ctx(), []) == []


def test_track_keeps_provenance_and_adds_the_track_tag():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100),
                        sources=("detect", "verify"))])

    assert stage(_ctx(), [])[0].sources == ("detect", "verify", "track")


def test_track_does_not_duplicate_an_existing_track_tag():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100),
                        sources=("track",))])

    assert stage(_ctx(), [])[0].sources == ("track",)


def test_track_never_changes_a_current_box():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    current = _box("person", (0, 0, 100, 100))

    out = stage(_ctx(), [current])

    assert out[0] == current
    assert out[0].cls == "person"


def test_track_reset_forgets_the_previous_frame():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    stage.reset()

    assert stage(_ctx(), []) == []


def test_track_clamps_a_propagated_box_to_the_current_frame():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 3000, 3000))])

    assert stage(_ctx(), [])[0].xyxy == (0, 0, 2048, 1536)


def test_track_drops_a_propagated_box_clamped_away_without_a_warp():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (3000, 3000, 3100, 3100))])
    ctx = _ctx()

    assert stage(ctx, []) == []
    assert ctx.stage_counts["track"]["dropped"] == 1


def test_track_does_not_propagate_across_a_frame_size_change():
    """A different frame size is a different coordinate space: a previous
    box from 15224x5583 says nothing about a 7571x2619 frame."""
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(image_size=(15224, 5583)),
          [_box("telehandler", (14000, 5000, 15224, 5583))])
    ctx = _ctx(image_size=(7571, 2619))

    assert stage(ctx, []) == []
    assert ctx.stage_counts["track"]["size_changed"] == 1
    assert ctx.stage_counts["track"]["propagated"] == 0


def test_track_keeps_every_box_inside_a_mixed_size_frame():
    """Plan Section 8.1: boxes stay inside image bounds after every stage."""
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(image_size=(15224, 5583)),
          [_box("telehandler", (14000, 5000, 15224, 5583))])
    current = _box("person", (10, 10, 100, 100))
    ctx = _ctx(image_size=(7571, 2619))

    out = stage(ctx, [current])

    width, height = ctx.image_size
    for box in out:
        x1, y1, x2, y2 = box.xyxy
        assert 0 <= x1 <= x2 <= width
        assert 0 <= y1 <= y2 <= height


# --- track: warping ---------------------------------------------------------

def test_track_matches_after_the_warp_moves_the_previous_box():
    from experiment.stages.track import make_track

    warper = FakeWarper(affine=SHIFT_100)
    stage = make_track(warper=warper)
    stage(_ctx(frame_path=Path("prev.jpg")),
          [_box("telehandler", (0, 0, 100, 100))])
    current = _box("telehandler", (100, 0, 200, 100))

    assert stage(_ctx(frame_path=Path("cur.jpg")), [current]) == [current]
    assert warper.calls == [(Path("prev.jpg"), Path("cur.jpg"))]


def test_track_without_a_warp_does_not_associate_disjoint_boxes():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])

    assert len(stage(_ctx(), [_box("telehandler",
                                  (100, 0, 200, 100))])) == 2


def test_track_does_not_warp_without_a_previous_frame():
    from experiment.stages.track import make_track

    warper = FakeWarper(affine=SHIFT_100)
    make_track(warper=warper)(_ctx(), [_box("telehandler")])

    assert warper.calls == []


def test_track_propagates_the_warped_box():
    from experiment.stages.track import make_track

    stage = make_track(
        warper=FakeWarper(affine=(1.0, 0.0, 50.0, 0.0, 1.0, 25.0)))
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100), 0.7, ("detect",))])

    assert stage(_ctx(), []) == [
        _box("telehandler", (50, 25, 150, 125), 0.7, ("detect", "track"))]


def test_track_counts_a_failed_warp_and_propagates_unwarped():
    from experiment.stages.track import make_track

    stage = make_track(warper=FakeWarper(affine=None))
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    ctx = _ctx()

    out = stage(ctx, [])

    assert out[0].xyxy == (0, 0, 100, 100)
    assert ctx.stage_counts["track"]["warp_failed"] == 1
    assert ctx.stage_counts["track"]["warped"] == 0


def test_track_records_the_ecc_correlation_score():
    from experiment.stages.track import make_track

    stage = make_track(
        warper=FakeWarper(affine=SHIFT_100, cc=0.42), min_cc=0.0)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    ctx = _ctx()

    stage(ctx, [])

    assert ctx.stage_counts["track"]["warp_cc"] == pytest.approx(0.42)
    assert ctx.stage_counts["track"]["warped"] == 1


def test_track_rejects_a_warp_below_min_cc():
    from experiment.stages.track import make_track

    stage = make_track(
        warper=FakeWarper(affine=SHIFT_100, cc=0.2), min_cc=0.5)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    ctx = _ctx()

    out = stage(ctx, [])

    assert out[0].xyxy == (0, 0, 100, 100)  # unwarped fallback
    assert ctx.stage_counts["track"]["warp_cc"] == pytest.approx(0.2)
    assert ctx.stage_counts["track"]["warped"] == 0
    assert ctx.stage_counts["track"]["warp_rejected"] == 1


def test_track_default_min_cc_rejects_a_meaningless_warp():
    """The default is conservative: a near-zero correlation must not move
    boxes, a perfect one must."""
    from experiment.stages.track import make_track

    rejected = make_track(warper=FakeWarper(affine=SHIFT_100, cc=0.0))
    accepted = make_track(warper=FakeWarper(affine=SHIFT_100, cc=1.0))
    for stage in (rejected, accepted):
        stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    rejected_ctx, accepted_ctx = _ctx(), _ctx()

    rejected(rejected_ctx, [])
    accepted(accepted_ctx, [])

    assert rejected_ctx.stage_counts["track"]["warped"] == 0
    assert accepted_ctx.stage_counts["track"]["warped"] == 1


@pytest.mark.parametrize("bad", [True, "0.5", float("nan"), 2.0])
def test_track_rejects_a_bad_min_cc(bad):
    from experiment.stages.track import make_track

    with pytest.raises(ValueError, match="min_cc"):
        make_track(warper=None, min_cc=bad)


def test_track_drops_a_warped_box_clamped_away():
    from experiment.stages.track import make_track

    stage = make_track(
        warper=FakeWarper(affine=(1.0, 0.0, 5000.0, 0.0, 1.0, 0.0)))
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    ctx = _ctx()

    assert stage(ctx, []) == []
    assert ctx.stage_counts["track"]["dropped"] == 1


def test_track_counts():
    from experiment.stages.track import make_track

    stage = make_track(
        warper=FakeWarper(affine=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0)))
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100)),
                   _box("telehandler", (500, 500, 600, 600))])
    ctx = _ctx()

    stage(ctx, [_box("telehandler", (0, 0, 100, 100))])

    assert ctx.stage_counts["track"] == {
        "matched": 1, "propagated": 1, "warped": 1, "warp_failed": 0,
        "warp_rejected": 0, "warp_cc": 1.0, "dropped": 0, "size_changed": 0,
        "unanchored": 0}


def test_track_counts_exist_with_no_previous_frame():
    from experiment.stages.track import make_track

    ctx = _ctx()

    make_track(warper=None)(ctx, [])

    assert ctx.stage_counts["track"] == {
        "matched": 0, "propagated": 0, "warped": 0, "warp_failed": 0,
        "warp_rejected": 0, "warp_cc": 0.0, "dropped": 0, "size_changed": 0,
        "unanchored": 0}


@pytest.mark.parametrize("bad", [0, -0.1, 1.5, True])
def test_track_rejects_a_bad_iou_threshold(bad):
    from experiment.stages.track import make_track

    with pytest.raises(ValueError, match="iou_threshold"):
        make_track(warper=None, iou_threshold=bad)


# --- track: the anchor requirement (A5) ------------------------------------

def test_track_require_anchor_propagates_only_detector_anchored_boxes():
    from experiment.stages.track import make_track

    stage = make_track(warper=None, require_anchor=True)
    stage(_ctx(), [
        _box("telehandler", (0, 0, 100, 100), sources=("detect",)),
        _box("person", (500, 500, 600, 600), sources=("find_all",)),
    ])
    ctx = _ctx()

    out = stage(ctx, [])

    assert out == [
        _box("telehandler", (0, 0, 100, 100), 0.5, ("detect", "track"))]
    assert ctx.stage_counts["track"]["unanchored"] == 1


def test_track_require_anchor_accepts_a_tightened_detector_box():
    """tighten keeps the original provenance: the detector anchor survives."""
    from experiment.stages.track import make_track

    stage = make_track(warper=None, require_anchor=True)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100),
                        sources=("detect", "tighten"))])

    assert len(stage(_ctx(), [])) == 1


def test_track_require_anchor_still_matches_an_unanchored_box():
    """Association is not propagation: a matched box adds nothing."""
    from experiment.stages.track import make_track

    stage = make_track(warper=None, require_anchor=True)
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100),
                        sources=("find_all",))])
    current = _box("telehandler", (0, 0, 100, 100))

    assert stage(_ctx(), [current]) == [current]


def test_track_without_require_anchor_propagates_every_box():
    from experiment.stages.track import make_track

    stage = make_track(warper=None)
    stage(_ctx(), [_box("person", (0, 0, 10, 10), sources=("find_all",))])

    assert len(stage(_ctx(), [])) == 1


@pytest.mark.parametrize("bad", ["true", 1, 0, None])
def test_track_rejects_a_non_bool_require_anchor(bad):
    from experiment.stages.track import make_track

    with pytest.raises(ValueError, match="require_anchor"):
        make_track(warper=None, require_anchor=bad)


# --- track: the ECC warp is optional ---------------------------------------

def test_warp_box_maps_the_corners_and_returns_the_enclosing_box():
    from experiment.stages.track import warp_box

    # 90-degree rotation: (x, y) -> (-y, x).
    assert warp_box((10, 20, 30, 40), (0.0, -1.0, 0.0, 1.0, 0.0, 0.0)) == (
        -40.0, 10.0, -20.0, 30.0)


def test_ecc_warp_is_skipped_when_cv2_is_unavailable(monkeypatch):
    import experiment.stages.track as track_module

    monkeypatch.setattr(track_module, "_cv2", lambda: None)
    stage = track_module.make_track()  # the default warper is the ECC one
    stage(_ctx(), [_box("telehandler", (0, 0, 100, 100))])
    ctx = _ctx()

    out = stage(ctx, [])

    assert out[0].xyxy == (0, 0, 100, 100)  # propagated unwarped
    assert ctx.stage_counts["track"]["warp_failed"] == 1


def test_ecc_warper_returns_none_without_cv2(monkeypatch):
    import experiment.stages.track as track_module

    monkeypatch.setattr(track_module, "_cv2", lambda: None)

    assert track_module.ecc_warper(Path("a.jpg"), Path("b.jpg")) is None


def test_ecc_warper_returns_none_on_a_frame_size_mismatch(monkeypatch):
    """The two frames are different coordinate spaces: never resize one to
    the other and report the resulting warp as if it were in-frame."""
    from types import SimpleNamespace

    import experiment.stages.track as track_module

    class FakeImage:
        def __init__(self, shape):
            self.shape = shape

    resizes = []
    fake = SimpleNamespace(
        IMREAD_GRAYSCALE=0,
        imread=lambda path, flag: FakeImage(
            (480, 640, 3) if str(path) == "prev.jpg" else (240, 320, 3)),
        resize=lambda *args: resizes.append(args),
        findTransformECC=lambda *args: pytest.fail("ECC must not run"),
    )
    monkeypatch.setattr(track_module, "_cv2", lambda: fake)

    assert track_module.ecc_warper(Path("prev.jpg"), Path("cur.jpg")) is None
    assert resizes == []


def test_ecc_warper_estimates_a_translation(tmp_path):
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    from experiment.stages.track import ecc_warper, warp_box

    rng = numpy.random.default_rng(0)
    image = (rng.random((240, 320)) * 255).astype(numpy.uint8)
    shifted = cv2.warpAffine(
        image, numpy.float32([[1, 0, 7], [0, 1, -5]]), (320, 240))
    previous = tmp_path / "prev.png"
    current = tmp_path / "cur.png"
    cv2.imwrite(str(previous), image)
    cv2.imwrite(str(current), shifted)

    estimate = ecc_warper(previous, current)

    assert estimate is not None
    assert 0.9 < estimate.cc <= 1.0
    assert warp_box((100, 100, 200, 200), estimate.affine) == pytest.approx(
        (107, 95, 207, 195), abs=2)


# --- the counts channel through the runner ---------------------------------

class FakeClock:
    """Injected monotonic clock: every read advances by ``step`` seconds."""

    def __init__(self, step=0.1):
        self.mono = 100.0
        self.step = step

    def monotonic(self):
        self.mono += self.step
        return self.mono


def test_stage_counts_merge_into_the_prediction_stages_map():
    """find_all's counts and track's across-frame counts reach the record."""
    from experiment.config import validate_arm_config
    from experiment.record import validate_prediction
    from experiment.stages.find_all import make_find_all
    from experiment.stages.track import make_track
    from run_arm import box_to_record, run_frame

    class OnceFinder:
        """Adds one box on its first call, nothing on the next frame."""

        def __init__(self):
            self.calls = 0

        def find_all(self, image_path, concept, min_score=0.0):
            self.calls += 1
            if self.calls == 1:
                return [_box("telehandler", (100, 100, 200, 200))]
            return []

    stages = validate_arm_config({
        "arm": "A4", "name": "toy_find_all_track", "seed": 0,
        "stages": [
            {"stage": "find_all"}, {"stage": "track"}, {"stage": "fuse"}],
    }).stages
    registry = {
        "find_all": make_find_all(
            OnceFinder(), {"telehandler": "telehandler"}, max_new=1),
        "track": make_track(warper=None),
        "fuse": lambda ctx, boxes: boxes,
    }
    clock = FakeClock()

    _boxes1, _timing1, counts1 = run_frame(_ctx(), stages, registry, clock)
    boxes2, timing2, counts2 = run_frame(_ctx(), stages, registry, clock)

    assert counts1["find_all"]["added"] == 1
    assert counts1["track"] == {
        "matched": 0, "propagated": 0, "warped": 0, "warp_failed": 0,
        "warp_rejected": 0, "warp_cc": 0.0, "dropped": 0,
        "size_changed": 0, "unanchored": 0, "in": 1, "out": 1}
    # Frame 2: the auditor found nothing, the tracker carried frame 1's box.
    assert counts2["find_all"]["added"] == 0
    assert counts2["track"] == {
        "matched": 0, "propagated": 1, "warped": 0, "warp_failed": 0,
        "warp_rejected": 0, "warp_cc": 0.0, "dropped": 0,
        "size_changed": 0, "unanchored": 0, "in": 0, "out": 1}
    assert counts2["fuse"] == {"in": 1, "out": 1}  # no count pollution
    assert [box.sources for box in boxes2] == [("find_all", "track")]
    validate_prediction({
        "frame": "frame.jpg", "arm": "A4", "seed": 0,
        "boxes": [box_to_record(box) for box in boxes2],
        "timing_ms": timing2, "stages": counts2,
    })
