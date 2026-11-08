"""Tests for the exclusion arithmetic in scripts/preflight.py.

This is one of the two agreed test seams. Nothing here tests model behaviour:
only which boxes are eligible, which are excluded, and why.
"""

import pytest

from preflight import (  # noqa: E402
    IntegrityError,
    assert_unique_crop_paths,
    load_boxes,
    load_spent,
    partition_boxes,
    validate_spent,
)


def entry(image, statuses, cls="telehandler"):
    """One annotations.json entry with one box per status."""
    return {
        "image": image,
        "source": "dump",
        "group": "api/test",
        "width": 100,
        "height": 100,
        "boxes": [
            {"key": f"k{idx}", "class": cls, "label": cls.title(),
             "status": status, "drawn": True, "box_xyxy": [0, 0, 1, 1],
             "box_yolo": [0, 0, 0, 0], "score": None}
            for idx, status in enumerate(statuses)
        ],
    }


def test_duplicate_crop_path_excludes_both_boxes():
    """Two images with the same basename and same status claim one crop path."""
    boxes = load_boxes([
        entry("images/dump/api/x/20260101_000000__1.jpg", ["good"]),
        entry("images/inf/cv2/20260101_000000__1.jpg", ["good"]),
    ])

    result = partition_boxes(boxes)

    assert result.eligible == []
    assert len(result.excluded) == 2
    assert {e.reasons for e in result.excluded} == {("crop_path_collision",)}


def test_shared_basename_with_different_status_is_not_a_collision():
    """Same basename, same index, different status -> different crop paths.

    This is the measured proof case: the good and unjudged files named
    20260907_010440__3391738__1.jpg are different images, so status must come
    from annotations.json and the paths must not be treated as one crop.
    """
    boxes = load_boxes([
        entry("images/dump/api/x/20260907_010440__3391738.jpg", ["unjudged"]),
        entry("images/inf/cv2/20260907_010440__3391738.jpg", ["good"]),
    ])

    result = partition_boxes(boxes)

    assert len(result.eligible) == 1
    assert result.eligible[0].status == "good"
    assert len(result.excluded) == 1
    assert result.excluded[0].reasons == ("unjudged",)


def test_real_shared_basename_block_keeps_only_the_non_colliding_box():
    """Four boxes, two basenames, two statuses: only inf index 1 survives."""
    boxes = load_boxes([
        entry("images/dump/api/x/20260907_010440__3391738.jpg", ["good", "unjudged"]),
        entry("images/inf/cv2/20260907_010440__3391738.jpg", ["good", "good"]),
    ])

    result = partition_boxes(boxes)

    assert [(b.image, b.index) for b in result.eligible] == [
        ("images/inf/cv2/20260907_010440__3391738.jpg", 1)
    ]
    excluded = {(e.box.image, e.box.index): e.reasons
                for e in result.excluded}
    assert excluded == {
        ("images/dump/api/x/20260907_010440__3391738.jpg", 0):
            ("crop_path_collision",),
        ("images/inf/cv2/20260907_010440__3391738.jpg", 0):
            ("crop_path_collision",),
        ("images/dump/api/x/20260907_010440__3391738.jpg", 1):
            ("unjudged",),
    }


def test_unjudged_is_excluded_and_counted():
    boxes = load_boxes([
        entry("images/inf/cv2/a.jpg", ["good", "unjudged", "bad"]),
    ])

    result = partition_boxes(boxes)

    assert [b.status for b in result.eligible] == ["good", "bad"]
    assert [e.reasons for e in result.excluded] == [("unjudged",)]


def test_multiple_boxes_on_one_image_are_distinct():
    """Box identity is (image, positional index), so same-image boxes never collide."""
    boxes = load_boxes([
        entry("images/inf/cv2/a.jpg", ["good", "good", "bad"]),
    ])

    result = partition_boxes(boxes)

    assert len(result.eligible) == 3
    assert len({b.crop_rel for b in result.eligible}) == 3


def test_collision_is_by_crop_path_not_by_basename():
    """Same basename at a different index resolves to a different file."""
    boxes = load_boxes([
        entry("images/dump/api/x/20260101_000000__1.jpg", ["good", "good"]),
        entry("images/inf/cv2/20260101_000000__1.jpg", ["good"]),
    ])

    result = partition_boxes(boxes)

    # index 0 collides across the two images; index 1 exists only on the first
    assert len(result.excluded) == 2
    assert len(result.eligible) == 1
    assert result.eligible[0].crop_rel.endswith("__1.jpg")


def test_collision_and_unjudged_reasons_are_both_reported():
    boxes = load_boxes([
        entry("images/dump/api/x/a.jpg", ["unjudged"]),
        entry("images/inf/cv2/a.jpg", ["unjudged"]),
    ])

    result = partition_boxes(boxes)

    assert len(result.excluded) == 2
    assert {e.reasons for e in result.excluded} == {("crop_path_collision", "unjudged")}


def test_design_set_boxes_are_excluded_and_counted():
    boxes = load_boxes([
        entry("images/inf/cv2/a.jpg", ["good", "bad"]),
    ])
    spent = {boxes[0].box_id}

    result = partition_boxes(boxes, spent_ids=spent)

    assert [b.status for b in result.eligible] == ["bad"]
    assert result.excluded[0].reasons == ("design_set",)


def test_unknown_spent_id_is_rejected():
    boxes = load_boxes([entry("images/inf/cv2/a.jpg", ["good"])])

    with pytest.raises(ValueError, match="not a known box"):
        validate_spent(boxes, {"images/inf/cv2/missing.jpg::0"})


def test_spent_box_that_is_already_excluded_is_rejected():
    """A design crop must come from the pool that would otherwise be scored."""
    boxes = load_boxes([entry("images/dump/api/x/a.jpg", ["unjudged"])])

    with pytest.raises(ValueError, match="already excluded"):
        partition_boxes(boxes, {boxes[0].box_id})


def test_crop_path_is_built_from_status_class_stem_and_index():
    boxes = load_boxes([
        entry("images/dump/api/x/20260907_010440__3391738.jpg", ["good", "bad"]),
    ])

    assert boxes[0].crop_rel == "good/telehandler/20260907_010440__3391738__0.jpg"
    assert boxes[1].crop_rel == "bad/telehandler/20260907_010440__3391738__1.jpg"
    assert boxes[0].crop_display == "crops/good/telehandler/20260907_010440__3391738__0.jpg"
    assert boxes[0].box_id == "images/dump/api/x/20260907_010440__3391738.jpg::0"


def test_load_spent_accepts_box_id_strings(tmp_path):
    path = tmp_path / "spent.json"
    path.write_text('["images/inf/cv2/a.jpg::0"]', encoding="utf-8")

    assert load_spent(path) == {"images/inf/cv2/a.jpg::0"}


def test_load_spent_accepts_crop_objects(tmp_path):
    path = tmp_path / "spent.json"
    path.write_text(
        '{"crops": [{"image": "images/inf/cv2/a.jpg", "box_index": 1}]}',
        encoding="utf-8",
    )

    assert load_spent(path) == {"images/inf/cv2/a.jpg::1"}


def test_load_spent_rejects_a_malformed_object(tmp_path):
    path = tmp_path / "spent.json"
    path.write_text('{"boxes": []}', encoding="utf-8")

    with pytest.raises(ValueError, match="crops"):
        load_spent(path)


def test_unknown_status_is_rejected():
    """Status vocabulary is fixed; a typo must not be silently treated as unjudged."""
    bad = entry("images/inf/cv2/a.jpg", ["good"])
    bad["boxes"][0]["status"] = "maybe"

    with pytest.raises(ValueError, match="unknown status"):
        load_boxes([bad])


def test_assert_unique_crop_paths_raises_loudly():
    boxes = load_boxes([
        entry("images/dump/api/x/a.jpg", ["good"]),
        entry("images/inf/cv2/a.jpg", ["good"]),
    ])

    with pytest.raises(IntegrityError, match="same crop"):
        assert_unique_crop_paths(boxes)


def test_counts_match_the_measured_telehandler_arithmetic():
    """Miniature version of the real mix: 2 colliding good, 1 unjudged, rest clean."""
    boxes = load_boxes([
        entry("images/dump/api/x/a.jpg", ["good"]),
        entry("images/inf/cv2/a.jpg", ["good"]),
        entry("images/inf/cv2/b.jpg", ["unjudged"]),
        entry("images/inf/cv2/c.jpg", ["good", "bad"]),
    ])

    result = partition_boxes(boxes)

    assert result.counts() == {
        "total": 5,
        "eligible": 2,
        "eligible_good": 1,
        "eligible_bad": 1,
        "excluded": 3,
        "excluded_by_reason": {"crop_path_collision": 2, "unjudged": 1},
    }
