"""Unit tests for dashboard/sidecars.py (the P2 sidecar view).

Every rule of the reader contract has a case: missing vs empty files, torn
tails, malformed and duplicate rows, unknown classes/reasons, bounded replies,
geometry scaling and clamping, zero sizes, filters and every display string.
Fixtures are fabricated in tmp_path; no real run is read.
"""

import json
import math
from pathlib import Path

import pytest
from PIL import Image

from dashboard import sidecars


def write(path: Path, *rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(row if isinstance(row, str) else json.dumps(row))
            handle.write("\n")
    return path


def verify_row(**overrides):
    row = {"frame": "a.jpg", "class": "telehandler",
           "box_xyxy": [10.0, 20.0, 110.0, 220.0], "score": 0.42,
           "decision": "kept", "reason": "yes",
           "reply": '{"arm_attached_to_vehicle": true}'}
    row.update(overrides)
    return row


def tile_row(**overrides):
    row = {"frame": "a.jpg", "image_size": [2048, 1536], "tile_size": 1024,
           "overlap": 0.2,
           "windows": [[0, 0, 1024, 1024], [819, 0, 1024, 1024],
                       [1638, 0, 410, 1024]]}
    row.update(overrides)
    return row


@pytest.fixture
def run_dir(tmp_path):
    return tmp_path / "run"


# --- Parsing -----------------------------------------------------------------

def test_missing_file_is_not_recorded(run_dir):
    read = sidecars._read_sidecar(run_dir / "missing.jsonl",
                                 sidecars.validate_verify_row)
    assert read.exists is False
    assert read.rows == () and read.skipped == 0 and read.duplicates == 0
    assert read.first_problem is None


def test_empty_file_is_recorded_but_empty(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert read.exists is True
    assert read.rows == () and read.skipped == 0


def test_blank_lines_and_crlf_are_tolerated(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(
        b"\r\n" + json.dumps(verify_row()).encode() + b"\r\n\r\n")
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert len(read.rows) == 1 and read.skipped == 0


def test_torn_final_line_is_ignored_silently(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(verify_row()) + "\n{\"frame\": \"a.jp",
                     encoding="utf-8")
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert len(read.rows) == 1
    assert read.skipped == 0 and read.first_problem is None


def test_corrupt_complete_line_is_skipped_and_counted(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("{not json}\n" + json.dumps(verify_row()) + "\n",
                    encoding="utf-8")
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert len(read.rows) == 1
    assert read.skipped == 1
    assert read.first_problem.startswith("verify_boxes.jsonl:1: invalid JSON")


def test_non_object_line_is_skipped(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("[1, 2]\n" + json.dumps(verify_row()) + "\n",
                    encoding="utf-8")
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert len(read.rows) == 1 and read.skipped == 1
    assert "expected an object" in read.first_problem


def test_duplicate_rows_are_ignored_and_counted(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    row = verify_row()
    write(path, row, row, verify_row(score=0.5))
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert len(read.rows) == 2
    assert read.duplicates == 1


def test_invalid_row_is_counted_with_its_line_number(run_dir):
    path = run_dir / "verify_boxes.jsonl"
    path.parent.mkdir(parents=True)
    write(path, verify_row(), {"frame": "a.jpg"})
    read = sidecars._read_sidecar(path, sidecars.validate_verify_row)
    assert len(read.rows) == 1 and read.skipped == 1
    assert read.first_problem.startswith("verify_boxes.jsonl:2:")


def test_unreadable_path_is_reported_not_raised(run_dir):
    run_dir.mkdir(parents=True)
    read = sidecars._read_sidecar(run_dir, sidecars.validate_verify_row)
    assert read.exists is True and read.rows == ()
    assert "could not be read" in read.first_problem


# --- verify row validation ---------------------------------------------------

def test_verify_row_valid_is_normalized():
    row, issue = sidecars.validate_verify_row(verify_row())
    assert issue is None
    assert row["class"] == "telehandler" and row["decision"] == "kept"
    assert row["reason_documented"] is True
    assert row["reply_truncated"] is False


@pytest.mark.parametrize("overrides, message", [
    ({"frame": ""}, "frame"),
    ({"frame": 3}, "frame"),
    ({"class": None}, "class"),
    ({"box_xyxy": [1, 2, 3]}, "box_xyxy"),
    ({"box_xyxy": [1, 2, 3, "x"]}, "box_xyxy"),
    ({"box_xyxy": [1, 2, 3, float("nan")]}, "box_xyxy"),
    ({"score": None}, "score"),
    ({"score": 1.5}, "score"),
    ({"score": -0.1}, "score"),
    ({"score": True}, "score"),
    ({"score": float("inf")}, "score"),
    ({"decision": "maybe"}, "decision"),
    ({"reason": ""}, "reason"),
    ({"reason": 7}, "reason"),
    ({"reply": None}, "reply"),
])
def test_verify_row_rejects_partial_or_bad_fields(overrides, message):
    row, issue = sidecars.validate_verify_row(verify_row(**overrides))
    assert row is None
    assert message in issue


def test_verify_row_unknown_reason_is_kept_and_flagged():
    row, issue = sidecars.validate_verify_row(verify_row(reason="future_reason"))
    assert issue is None
    assert row["reason"] == "future_reason"
    assert row["reason_documented"] is False


def test_verify_row_unknown_class_is_kept_as_recorded():
    row, issue = sidecars.validate_verify_row(verify_row(**{"class": "ufo"}))
    assert issue is None and row["class"] == "ufo"


def test_verify_row_long_reply_is_bounded_and_flagged():
    reply = "x" * 500
    row, issue = sidecars.validate_verify_row(verify_row(reply=reply))
    assert issue is None
    assert len(row["reply"]) == sidecars.REPLY_MAX_CHARS
    assert row["reply_truncated"] is True
    assert row["reply_length"] == 500


def test_verify_row_exactly_max_reply_is_not_truncated():
    row, _ = sidecars.validate_verify_row(
        verify_row(reply="y" * sidecars.REPLY_MAX_CHARS))
    assert row["reply_truncated"] is False


def test_verify_row_inverted_box_is_normalized():
    row, _ = sidecars.validate_verify_row(
        verify_row(box_xyxy=[300, 400, 100, 200]))
    assert row["box_xyxy"] == [100, 200, 300, 400]


def test_verify_row_extra_fields_are_ignored():
    row, issue = sidecars.validate_verify_row(verify_row(future_field=1))
    assert issue is None and "future_field" not in row


# --- tile row validation -----------------------------------------------------

def test_tile_row_valid_is_normalized():
    row, issue = sidecars.validate_tile_row(tile_row())
    assert issue is None
    assert row["image_size"] == [2048, 1536]
    assert row["windows"][0] == [0, 0, 1024, 1024]


@pytest.mark.parametrize("overrides, message", [
    ({"frame": ""}, "frame"),
    ({"image_size": [0, 100]}, "image_size"),
    ({"image_size": [-1, 100]}, "image_size"),
    ({"image_size": [100]}, "image_size"),
    ({"image_size": [100.5, 100]}, "image_size"),
    ({"image_size": [True, 100]}, "image_size"),
    ({"tile_size": 0}, "tile_size"),
    ({"tile_size": 2.5}, "tile_size"),
    ({"overlap": 1.0}, "overlap"),
    ({"overlap": -0.1}, "overlap"),
    ({"overlap": "x"}, "overlap"),
    ({"windows": "nope"}, "windows"),
    ({"windows": [[0, 0, 0, 10]]}, "window"),
    ({"windows": [[-1, 0, 10, 10]]}, "window"),
    ({"windows": [[0, 0, 10]]}, "window"),
])
def test_tile_row_rejects_bad_fields(overrides, message):
    row, issue = sidecars.validate_tile_row(tile_row(**overrides))
    assert row is None
    assert message in issue


def test_tile_row_empty_windows_is_valid():
    row, issue = sidecars.validate_tile_row(tile_row(windows=[]))
    assert issue is None and row["windows"] == []


# --- One run -----------------------------------------------------------------

def test_load_run_sidecars_groups_and_orders(run_dir):
    write(run_dir / "tiles.jsonl", tile_row(frame="b.jpg"), tile_row(frame="a.jpg"))
    write(run_dir / "verify_boxes.jsonl",
          verify_row(frame="a.jpg"), verify_row(frame="a.jpg", score=0.9),
          verify_row(frame="c.jpg"))
    loaded = sidecars.load_run_sidecars(run_dir)
    assert loaded.tiles.exists and loaded.verify.exists
    assert set(loaded.tile_by_frame) == {"a.jpg", "b.jpg"}
    assert len(loaded.verify_by_frame["a.jpg"]) == 2
    assert loaded.frames == ("b.jpg", "a.jpg", "c.jpg")


def test_load_run_sidecars_last_tile_row_wins(run_dir):
    write(run_dir / "tiles.jsonl",
          tile_row(windows=[[0, 0, 10, 10]]),
          tile_row(windows=[[0, 0, 20, 20], [10, 10, 20, 20]]))
    loaded = sidecars.load_run_sidecars(run_dir)
    assert loaded.tile_replaced == 1
    assert len(loaded.tile_by_frame["a.jpg"]["windows"]) == 2


def test_load_run_sidecars_missing_files_are_not_recorded(run_dir):
    loaded = sidecars.load_run_sidecars(run_dir)
    assert loaded.tiles.exists is False and loaded.verify.exists is False
    assert loaded.frames == ()


def test_ordered_frames_manifest_first_then_extras():
    loaded = sidecars.RunSidecars(
        tiles=sidecars.JsonlRead("tiles.jsonl", True),
        verify=sidecars.JsonlRead("verify_boxes.jsonl", True),
        tile_by_frame={}, verify_by_frame={}, tile_replaced=0,
        frames=("b.jpg", "a.jpg", "zzz.jpg"))
    assert loaded.ordered_frames(["a.jpg", "b.jpg", "c.jpg"]) == [
        "a.jpg", "b.jpg", "zzz.jpg"]
    # A duplicated manifest entry can never double-count a frame.
    assert loaded.ordered_frames(["b.jpg", "a.jpg", "b.jpg"]) == [
        "b.jpg", "a.jpg", "zzz.jpg"]


# --- Geometry ----------------------------------------------------------------

def test_map_box_identity():
    rect = sidecars.map_box([10, 20, 110, 220], (2048, 1536), (2048, 1536))
    assert rect == {"x": 10, "y": 20, "width": 100, "height": 200,
                    "clipped": False}


def test_map_box_scales_down():
    rect = sidecars.map_box([0, 0, 100, 200], (1000, 1000), (500, 250))
    assert rect == {"x": 0, "y": 0, "width": 50, "height": 50, "clipped": False}


def test_map_box_scales_up():
    rect = sidecars.map_box([10, 10, 20, 20], (100, 100), (200, 400))
    assert rect == {"x": 20, "y": 40, "width": 20, "height": 40,
                    "clipped": False}


def test_map_box_clamps_out_of_bounds_and_flags_it():
    rect = sidecars.map_box([-10, -10, 150, 150], (100, 100), (100, 100))
    assert rect == {"x": 0, "y": 0, "width": 100, "height": 100,
                    "clipped": True}


def test_map_box_fully_outside_is_none():
    assert sidecars.map_box([200, 200, 300, 300], (100, 100), (100, 100)) is None


def test_map_box_zero_source_size_is_none():
    assert sidecars.map_box([0, 0, 10, 10], (0, 100), (100, 100)) is None
    assert sidecars.map_box([0, 0, 10, 10], (100, 100), (0, 0)) is None
    assert sidecars.map_box([0, 0, 10, 10], None, (100, 100)) is None


def test_map_box_degenerate_is_none():
    assert sidecars.map_box([10, 10, 10, 20], (100, 100), (100, 100)) is None
    assert sidecars.map_box([10, 10, 20, 10], (100, 100), (100, 100)) is None


def test_map_box_inverted_and_nonfinite():
    assert sidecars.map_box([30, 40, 10, 5], (100, 100), (100, 100)) == {
        "x": 10, "y": 5, "width": 20, "height": 35, "clipped": False}
    assert sidecars.map_box([0, 0, math.nan, 1], (100, 100), (100, 100)) is None
    assert sidecars.map_box("nope", (100, 100), (100, 100)) is None


def test_map_window_is_xywh():
    rect = sidecars.map_window([10, 20, 30, 40], (100, 100), (200, 200))
    assert rect == {"x": 20, "y": 40, "width": 60, "height": 80,
                    "clipped": False}
    assert sidecars.map_window([0, 0, 0, 10], (100, 100), (100, 100)) is None
    assert sidecars.map_window(None, (100, 100), (100, 100)) is None


def test_resolve_canvas_prefers_the_image():
    assert sidecars.resolve_canvas((320, 240), tile_row()) == {
        "width": 320, "height": 240, "source": "image"}
    assert sidecars.resolve_canvas(None, tile_row()) == {
        "width": 2048, "height": 1536, "source": "sidecar"}
    assert sidecars.resolve_canvas(None, None) is None


def test_image_dimensions_reads_the_header_only(tmp_path):
    path = tmp_path / "frame.png"
    Image.new("RGB", (320, 240), "white").save(path)
    assert sidecars.image_dimensions(path) == (320, 240)
    assert sidecars.image_dimensions(tmp_path / "missing.png") is None
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not an image")
    assert sidecars.image_dimensions(broken) is None
    assert sidecars.image_dimensions(None) is None


# --- Filters -----------------------------------------------------------------

def test_filter_verify_rows():
    rows = [
        {"class": "person", "reason": "yes"},
        {"class": "person", "reason": "clear_negative"},
        {"class": "mixer", "reason": "yes"},
    ]
    assert len(sidecars.filter_verify_rows(rows, "", "")) == 3
    assert len(sidecars.filter_verify_rows(rows, "person", "")) == 2
    assert len(sidecars.filter_verify_rows(rows, "", "yes")) == 2
    assert sidecars.filter_verify_rows(rows, "person", "yes") == [rows[0]]
    assert sidecars.filter_verify_rows(rows, "ufo", "") == []


def test_filter_options_include_all_values_and_the_active_one():
    rows = [{"class": "person"}, {"class": "mixer"}, {"class": "person"}]
    options = sidecars._filter_options(rows, "class", "All classes", "")
    assert [option["value"] for option in options] == ["", "mixer", "person"]
    assert options[0]["selected"] is True
    active = sidecars._filter_options(rows, "class", "All classes", "person")
    assert [o["value"] for o in active if o["selected"]] == ["person"]
    unknown = sidecars._filter_options(rows, "class", "All classes", "ufo")
    assert unknown[-1] == {"value": "ufo", "label": "ufo", "selected": True}


# --- The frame view ----------------------------------------------------------

def test_frame_view_with_no_sidecars_teaches_and_uses_the_image(run_dir, tmp_path):
    image = tmp_path / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=image, preview_url="/preview/a.jpg")
    assert view["canvas"] == {"width": 320, "height": 240, "source": "image"}
    assert view["image"]["servable"] is True
    assert view["tiling"]["recorded"] is False
    assert "not recorded" in view["tiling"]["note"]
    assert "no verify_boxes.jsonl" in view["verify"]["note"]
    assert view["verify"]["rows"] == []
    assert view["filters"]["visible"] is False
    assert view["notes"] == []  # the per-section notes already say it


def test_frame_view_draws_windows_and_boxes(run_dir, tmp_path):
    write(run_dir / "tiles.jsonl", tile_row(image_size=[320, 240], windows=[
        [0, 0, 160, 120], [160, 0, 160, 120]]))
    write(run_dir / "verify_boxes.jsonl",
          verify_row(box_xyxy=[10, 20, 110, 220], reply="{\"ok\": true}"),
          verify_row(decision="dropped", reason="clear_negative", score=0.31,
                     reply="{\"drum_visible\": false}"))
    image = tmp_path / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=image, preview_url="/preview/a.jpg")
    assert view["canvas"]["source"] == "image"
    assert [w["key"] for w in view["tiling"]["windows"]] == ["tile-0", "tile-1"]
    assert view["tiling"]["meta"] == "tile 1024 px · overlap 20% · 2 windows"
    assert [row["decision"] for row in view["verify"]["rows"]] == [
        "kept", "dropped"]
    assert view["verify"]["counts"] == "2 boxes recorded · 1 kept · 1 dropped"
    kept = view["verify"]["rows"][0]
    assert kept["summary"] == "Kept · telehandler · 0.42 · yes"
    assert kept["rect"] == {"x": 10, "y": 20, "width": 100, "height": 200,
                            "clipped": False}
    assert kept["reply_display"] == "{\"ok\": true}"
    assert view["verify"]["rows"][1]["summary"] == (
        "Dropped · telehandler · 0.31 · clear_negative")


def test_frame_view_scales_from_sidecar_to_image(run_dir, tmp_path):
    write(run_dir / "tiles.jsonl", tile_row(image_size=[1000, 1000], windows=[
        [0, 0, 500, 500]]))
    write(run_dir / "verify_boxes.jsonl", verify_row(box_xyxy=[100, 0, 200, 100]))
    image = tmp_path / "frame.png"
    Image.new("RGB", (500, 250), "white").save(image)  # half size, other aspect
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=image, preview_url="/preview/a.jpg")
    assert view["canvas"] == {"width": 500, "height": 250, "source": "image"}
    assert view["tiling"]["windows"][0]["width"] == 250
    assert view["tiling"]["windows"][0]["height"] == 125
    assert view["verify"]["rows"][0]["rect"]["width"] == 50
    assert any("scaled to the image" in note for note in view["notes"])


def test_frame_view_without_image_uses_the_sidecar_size(run_dir):
    write(run_dir / "tiles.jsonl", tile_row())
    write(run_dir / "verify_boxes.jsonl", verify_row())
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=None, preview_url="")
    assert view["canvas"] == {"width": 2048, "height": 1536,
                              "source": "sidecar"}
    assert view["image"]["servable"] is False
    assert "2048×1536" in view["image"]["note"]
    assert view["tiling"]["windows"][0]["width"] == 1024
    assert view["verify"]["rows"][0]["rect"] is not None


def test_frame_view_without_image_or_tiles_lists_boxes_but_cannot_draw(run_dir):
    write(run_dir / "verify_boxes.jsonl", verify_row())
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=None, preview_url="")
    assert view["canvas"] is None
    assert view["verify"]["rows"][0]["rect"] is None
    assert any("listed but not drawn" in note for note in view["notes"])


def test_frame_view_says_which_frames_have_sidecar_rows(run_dir):
    write(run_dir / "verify_boxes.jsonl",
          verify_row(frame="a.jpg"), verify_row(frame="b.jpg"),
          verify_row(frame="extra.jpg"))
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg", "b.jpg", "c.jpg"],
        run_dir=run_dir, image_path=None, preview_url="")
    joined = " ".join(view["notes"])
    assert "recorded for 2 of 3 manifest frames" in joined
    assert "not in the run manifest: extra.jpg" in joined


def test_frame_view_filters_narrow_the_boxes_not_the_tiling(run_dir, tmp_path):
    write(run_dir / "tiles.jsonl", tile_row(image_size=[320, 240]))
    write(run_dir / "verify_boxes.jsonl",
          verify_row(decision="kept", reason="yes"),
          verify_row(decision="dropped", reason="clear_negative"),
          verify_row(**{"class": "person"}, decision="dropped", reason="yes"))
    image = tmp_path / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=image, preview_url="/preview/a.jpg",
        class_filter="telehandler", reason_filter="yes")
    assert len(view["tiling"]["windows"]) == 1
    assert view["verify"]["shown"] == 1
    assert view["verify"]["rows"][0]["decision"] == "kept"
    assert view["verify"]["counts"] == (
        "3 boxes recorded · 1 kept · 2 dropped · showing 1")
    assert view["filters"]["clear_visible"] is True
    assert view["filters"]["visible"] is True
    assert view["filters"]["active"] == {"class": "telehandler",
                                         "reason": "yes"}
    assert [o["value"] for o in view["filters"]["classes"]] == [
        "", "person", "telehandler"]
    assert [o["value"] for o in view["filters"]["reasons"]] == [
        "", "clear_negative", "yes"]


def test_frame_view_no_match_filter_is_stated(run_dir):
    write(run_dir / "verify_boxes.jsonl", verify_row())
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=None, preview_url="", class_filter="ufo")
    assert view["verify"]["shown"] == 0
    assert "showing 0" in view["verify"]["counts"]
    assert any("match the active filters" in note for note in view["notes"])


def test_frame_view_counts_malformed_and_duplicate_rows(run_dir):
    write(run_dir / "verify_boxes.jsonl",
          verify_row(), verify_row(), "{broken}")
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=None, preview_url="")
    joined = " ".join(view["notes"])
    assert "1 duplicate row was ignored" in joined
    assert "1 malformed row was skipped" in joined


def test_frame_view_flags_undocumented_reason_and_truncated_reply(run_dir):
    write(run_dir / "verify_boxes.jsonl",
          verify_row(reason="future_reason", reply="z" * 400))
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=None, preview_url="")
    joined = " ".join(view["notes"])
    assert "outside the documented set" in joined
    assert "shown truncated" in joined
    assert len(view["verify"]["rows"][0]["reply_display"]) == 200


def test_frame_view_empty_reply_is_explained(run_dir):
    write(run_dir / "verify_boxes.jsonl", verify_row(reply=""))
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=None, preview_url="")
    assert "No reply was recorded" in view["verify"]["rows"][0]["reply_display"]


def test_frame_view_unknown_frame_with_recorded_sidecars(run_dir, tmp_path):
    write(run_dir / "tiles.jsonl", tile_row(frame="other.jpg"))
    write(run_dir / "verify_boxes.jsonl", verify_row(frame="other.jpg"))
    image = tmp_path / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg", "other.jpg"],
        run_dir=run_dir, image_path=image, preview_url="/preview/a.jpg")
    assert view["tiling"]["note"] == "No tiling row was recorded for this frame."
    assert view["verify"]["note"] == "No verify boxes were recorded for this frame."


def test_frame_view_never_prints_null_nan_or_none(run_dir, tmp_path):
    write(run_dir / "tiles.jsonl", tile_row(image_size=[320, 240]))
    write(run_dir / "verify_boxes.jsonl",
          verify_row(reply="line\nwith html <script>alert(1)</script>"))
    image = tmp_path / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    view = sidecars.build_frame_view(
        "run-1", "a.jpg", manifest_frames=["a.jpg"], run_dir=run_dir,
        image_path=image, preview_url="/preview/a.jpg")

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from strings(item)

    for text in strings(view):
        lowered = text.lower()
        assert "null" not in lowered, text
        assert "nan" not in lowered, text
        assert "none" not in lowered, text
