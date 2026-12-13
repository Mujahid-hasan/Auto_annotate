"""Box outcomes: gold loading, IoU matching and the per-box view.

Pure functions only - every payload is a Python dict shaped like the real
gold files (gold_annotation.json references + gold_manifest.json states), so
no dataset or run directory is read.
"""

import pytest

from dashboard import outcomes


def gold_payload(**classes):
    """A references-shaped annotation: class -> frame -> entries."""
    return {"references": {
        cls: {"frame.jpg": entries} for cls, entries in classes.items()}}


def manifest_payload(states=None, frame="frame.jpg"):
    return {"schema_version": 1,
            "frames": [{"image": frame, "states": states or {}}]}


def entry(box, cls="person", score=0.9, sources=("detect",)):
    return {"class": cls, "box_xyxy": list(box), "score": score,
            "sources": list(sources)}


def verify(box, cls="person", decision="kept", reason="yes", reply=""):
    return {"class": cls, "box_xyxy": list(box), "score": 0.8,
            "decision": decision, "reason": reason,
            "reason_documented": True, "reply": reply,
            "reply_truncated": False}


# --- Geometry ---------------------------------------------------------------

def test_iou_basics():
    assert outcomes.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert outcomes.iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    # Half of the first box is inside the second: 50 / 150.
    assert outcomes.iou([0, 0, 10, 10], [5, 0, 15, 10]) == pytest.approx(50 / 150)


def test_iou_is_zero_for_unusable_boxes():
    assert outcomes.iou(None, [0, 0, 1, 1]) == 0.0
    assert outcomes.iou([0, 0, 1], [0, 0, 1, 1]) == 0.0
    assert outcomes.iou([0, 0, float("nan"), 1], [0, 0, 1, 1]) == 0.0
    assert outcomes.iou([True, 0, 1, 1], [0, 0, 1, 1]) == 0.0


def test_normalize_box_orders_corners():
    assert outcomes.normalize_box([30, 40, 10, 5]) == (10, 5, 30, 40)
    assert outcomes.normalize_box([0, 0, 0, 0]) == (0, 0, 0, 0)
    assert outcomes.normalize_box("nope") is None


def test_box_text_has_no_fake_decimal_tail():
    assert outcomes.box_text([1.0, 2.5, 30.0, 40.0]) == "1, 2.5, 30, 40"
    assert outcomes.box_text(None) == "—"


# --- Gold loading -----------------------------------------------------------

def test_gold_boxes_keep_only_good_drawn_references():
    annotation = gold_payload(person=[
        {"box_xyxy": [0, 0, 10, 10], "status": "good", "drawn": True},
        {"box_xyxy": [1, 1, 9, 9], "status": "bad", "drawn": True},
        {"box_xyxy": [2, 2, 8, 8], "status": "good", "drawn": False},
    ])
    gold = outcomes.gold_from_payloads(annotation, manifest_payload(), "frame.jpg")
    assert [box["box"] for box in gold.boxes] == [(0.0, 0.0, 10.0, 10.0)]
    assert gold.available is True
    assert gold.notes == []


def test_gold_manifest_states_are_read_for_the_frame():
    gold = outcomes.gold_from_payloads(
        gold_payload(), manifest_payload({"person": "present",
                                          "mixer": "unannotated"}),
        "frame.jpg")
    assert gold.states == {"person": "present", "mixer": "unannotated"}
    assert gold.judged("person") is True
    assert gold.judged("mixer") is False


def test_gold_frame_missing_from_the_manifest_is_noted():
    gold = outcomes.gold_from_payloads(gold_payload(), manifest_payload(),
                                       "other.jpg")
    assert any("no row for other.jpg" in note for note in gold.notes)


def test_gold_missing_files_are_notes_never_exceptions():
    gold = outcomes.gold_from_payloads(None, None, "frame.jpg")
    assert gold.boxes == [] and gold.states == {}
    assert gold.available is False
    assert any("gold manifest is missing" in note for note in gold.notes)
    assert any("gold annotations are missing" in note for note in gold.notes)


def test_gold_malformed_entry_is_skipped_with_a_note():
    annotation = gold_payload(person=[
        {"box_xyxy": [0, 0, "x", 10], "status": "good", "drawn": True},
        {"box_xyxy": [1, 1, 5, 5], "status": "good", "drawn": True},
    ])
    gold = outcomes.gold_from_payloads(annotation, manifest_payload(), "frame.jpg")
    assert len(gold.boxes) == 1
    assert any("no usable coordinates" in note for note in gold.notes)


# --- The view ---------------------------------------------------------------

def view(predictions, verify_rows=(), gold=None, class_filter="",
         reason_filter=""):
    gold = gold or outcomes.gold_from_payloads(
        gold_payload(person=[{"box_xyxy": [0, 0, 10, 10], "status": "good",
                              "drawn": True}]),
        manifest_payload({"person": "present", "telehandler": "verified absent"}),
        "frame.jpg")
    return outcomes.build_outcome_view(
        "run-1", "frame.jpg", predictions=predictions,
        verify_rows=list(verify_rows), gold=gold,
        class_filter=class_filter, reason_filter=reason_filter)


def test_matching_prediction_is_tp_missed_gold_is_fn():
    body = view([entry([1, 1, 9, 9])])
    assert body["summary"]["tp"] == 1
    assert body["summary"]["fp"] == 0
    assert body["summary"]["fn"] == 0
    assert body["summary"]["text"] == "TP 1 / FP 0 / FN 0"
    assert body["rows"][0]["outcome"] == "tp"
    assert body["rows"][0]["iou"] == "0.64"


def test_unmatched_prediction_is_fp_and_unmatched_gold_is_fn():
    body = view([entry([50, 50, 60, 60])])
    assert body["summary"]["text"] == "TP 0 / FP 1 / FN 1"
    assert body["rows"][0]["outcome"] == "fp"
    assert [row["box_text"] for row in body["missed"]] == ["0, 0, 10, 10"]


def test_matching_is_per_class():
    body = view([entry([0, 0, 10, 10], cls="telehandler")])
    # The person gold box is not matched by a telehandler prediction.
    assert body["summary"]["tp"] == 0
    assert body["summary"]["fp"] == 1
    assert body["summary"]["fn"] == 1


def test_unannotated_class_is_not_judged_not_a_false_positive():
    gold = outcomes.gold_from_payloads(
        gold_payload(), manifest_payload({"person": "present",
                                          "mixer": "unannotated"}),
        "frame.jpg")
    body = view([entry([50, 50, 60, 60], cls="mixer")], gold=gold)
    assert body["rows"][0]["outcome"] == "unjudged"
    assert body["summary"]["fp"] == 0
    assert body["summary"]["unjudged"] == 1


def test_unknown_class_is_listed_but_not_counted_as_fp():
    body = view([], verify_rows=[verify([20, 20, 30, 30], cls="ufo",
                                        reason="future_reason")])
    row = next(row for row in body["rows"] if row["class"] == "ufo")
    assert row["outcome"] == "unjudged"
    assert row["verify"]["reason"] == "future_reason"
    assert body["summary"]["fp"] == 0


def test_verify_decision_is_attached_to_the_final_box():
    body = view([entry([1, 1, 9, 9])],
                verify_rows=[verify([1, 1, 9, 9], decision="kept",
                                    reason="score_gate")])
    row = body["rows"][0]
    assert row["kind"] == "final"
    assert row["verify"]["decision"] == "kept"
    assert row["accepted"] is True
    assert body["summary"]["accepted"] == 1


def test_discarded_box_is_listed_but_not_in_the_summary():
    body = view([entry([1, 1, 9, 9])],
                verify_rows=[verify([1, 1, 9, 9], decision="kept"),
                             verify([50, 50, 60, 60], decision="dropped",
                                    reason="ambiguous")])
    assert body["summary"]["tp"] == 1
    assert body["summary"]["fp"] == 0
    assert body["summary"]["discarded"] == 1
    dropped = next(row for row in body["rows"] if row["discarded"])
    assert dropped["kind_label"] == "Discarded by verify"


def test_a_dropped_duplicate_cannot_steal_the_final_box_gold_match():
    body = view([entry([1, 1, 9, 9])],
                verify_rows=[verify([0, 0, 10, 10], decision="dropped")])
    assert body["summary"]["tp"] == 1
    assert body["summary"]["fp"] == 0
    assert body["summary"]["fn"] == 0


def test_filters_narrow_rows_and_missed_but_not_the_summary():
    body = view([entry([1, 1, 9, 9]), entry([50, 50, 60, 60], cls="telehandler")],
                class_filter="telehandler")
    assert body["shown"] == 1
    assert [row["class"] for row in body["rows"]] == ["telehandler"]
    assert body["summary"]["tp"] == 1  # the whole frame is still summarised
    assert body["missed"] == []
    assert body["filters"]["active"] is True


def test_reason_filter_requires_a_verify_row():
    body = view([entry([1, 1, 9, 9])],
                verify_rows=[verify([1, 1, 9, 9], reason="score_gate")],
                reason_filter="score_gate")
    assert body["shown"] == 1
    body = view([entry([1, 1, 9, 9])], reason_filter="score_gate")
    assert body["shown"] == 0
    assert any("match the active filters" in note for note in body["notes"])


# --- Right / wrong classification -------------------------------------------

def gold_boxes(*entries):
    return [{"key": f"gold-{index}", "class": cls, "box": outcomes.normalize_box(box)}
            for index, (cls, box) in enumerate(entries)]


def test_accurate_is_same_class_at_iou_half():
    classified = outcomes.classify_predictions(
        [entry([0, 0, 10, 10])], gold_boxes(("person", [0, 0, 10, 10])))
    [row] = classified["rows"]
    assert row["category"] == "accurate"
    assert row["iou"] == "1.00"
    assert classified["missed"] == []


def test_position_mismatch_is_same_class_below_the_threshold():
    # Half the box is off: IoU 50/150 = 0.33, same class.
    classified = outcomes.classify_predictions(
        [entry([0, 0, 10, 10])], gold_boxes(("person", [5, 0, 15, 10])))
    [row] = classified["rows"]
    assert row["category"] == "position"


def test_class_mismatch_is_a_high_overlap_with_another_label():
    classified = outcomes.classify_predictions(
        [entry([0, 0, 10, 10], cls="mixer")],
        gold_boxes(("person", [0, 0, 10, 10])))
    [row] = classified["rows"]
    assert row["category"] == "class"
    assert row["gold_class"] == "person"


def test_extra_is_a_box_with_no_real_overlap():
    classified = outcomes.classify_predictions(
        [entry([100, 100, 120, 120])], gold_boxes(("person", [0, 0, 10, 10])))
    [row] = classified["rows"]
    assert row["category"] == "extra"


def test_missed_is_gold_left_unmatched():
    classified = outcomes.classify_predictions(
        [entry([0, 0, 10, 10])],
        gold_boxes(("person", [0, 0, 10, 10]), ("telehandler", [50, 50, 80, 80])))
    assert [row["class"] for row in classified["missed"]] == ["telehandler"]
    assert classified["counts"]["missed"] == 1


def test_unjudged_is_a_class_the_humans_did_not_annotate():
    classified = outcomes.classify_predictions(
        [entry([100, 100, 120, 120], cls="mixer")], gold_boxes(),
        lambda cls: cls != "mixer")
    [row] = classified["rows"]
    assert row["category"] == "unjudged"


def test_matching_is_one_to_one_and_greedy():
    # Two overlapping proposals for one gold box: one accurate, one extra.
    classified = outcomes.classify_predictions(
        [entry([0, 0, 10, 10]), entry([1, 1, 11, 11])],
        gold_boxes(("person", [0, 0, 10, 10])))
    assert [row["category"] for row in classified["rows"]] == [
        "accurate", "extra"]


def test_counts_cover_every_kind():
    classified = outcomes.classify_predictions(
        [entry([0, 0, 10, 10]), entry([105, 0, 115, 10]),
         entry([30, 30, 40, 40], cls="mixer"), entry([300, 300, 310, 310])],
        gold_boxes(("person", [0, 0, 10, 10]),
                   ("person", [100, 0, 110, 10]),
                   ("person", [30, 30, 40, 40]),
                   ("telehandler", [200, 200, 220, 220])))
    counts = classified["counts"]
    assert counts["gold"] == 4 and counts["proposed"] == 4
    assert counts["accurate"] == 1
    assert counts["position"] == 1
    assert counts["class"] == 1
    assert counts["missed"] == 1
    assert counts["extra"] == 1


def test_match_summary_is_the_owner_shaped_sentence():
    counts = {"gold": 30, "proposed": 35, "accurate": 25, "position": 3,
              "class": 2, "missed": 4, "extra": 1, "unjudged": 0}
    line = outcomes.match_summary(counts)
    assert line == ("Ground truth has 30 objects; you proposed 35 - 25 "
                    "accurate, 3 with clearly different box positions, 2 with "
                    "a different class, 4 missed, 1 extra.")


def test_match_summary_singular_and_unjudged():
    counts = {"gold": 1, "proposed": 2, "accurate": 1, "position": 0,
              "class": 0, "missed": 0, "extra": 0, "unjudged": 1}
    line = outcomes.match_summary(counts)
    assert "has 1 object;" in line
    assert "1 not judged" in line


def test_match_summary_without_gold_is_honest():
    line = outcomes.match_summary({}, gold_available=False)
    assert "Gold labels are unavailable" in line
    assert "not scored" in line


def _gold_read(boxes, states=None, available=True):
    return outcomes.GoldRead(
        [{"key": f"gold-{index}", "class": cls, "box": outcomes.normalize_box(box)}
         for index, (cls, box) in enumerate(boxes)],
        states or {}, [], available)


def test_build_match_view_two_tabs_and_one_legend():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg",
        predictions=[entry([0, 0, 10, 10])],
        verify_rows=[verify([0, 0, 10, 10]),
                     verify([50, 50, 60, 60], decision="dropped",
                            reason="ambiguous")],
        gold=_gold_read([("person", [0, 0, 10, 10]),
                         ("telehandler", [200, 200, 220, 220])]),
        source_size=(320, 240), canvas_size=(160, 120))
    assert [tab["label"] for tab in view["tabs"]] == [
        "Ground truth", "Experiment result"]
    assert [tab["value"] for tab in view["tabs"]] == [
        "ground_truth", "result"]
    # One legend: colour is the outcome, style is the source/decision.
    styles = [item["style"] for item in view["legend"]["items"]]
    for style in ("accurate", "position", "class", "extra", "missed",
                  "unjudged", "kept", "dropped", "gold", "tiling"):
        assert style in styles, style
    # Every drawn box carries one of the styles and its class as an attribute.
    for row in view["result"]:
        assert row["style"] in styles, row
        assert row["style"] == row["category"] or row["style"] in (
            "kept", "dropped"), row
    # Ground truth is mapped into the served canvas.
    gt = view["ground_truth"][0]
    assert gt["rect"]["x"] == 0 and gt["rect"]["width"] == 5
    assert gt["style"] == "gold"
    assert len(view["ground_truth"]) == 2
    assert "Ground truth: 2 objects" in view["tabs"][0]["summary"]
    # The verify box not in the final output is drawn separately, not doubled.
    verify_only = [row for row in view["result"] if row["kind"] == "verify"]
    assert len(verify_only) == 1
    assert verify_only[0]["decision"] == "dropped"
    assert verify_only[0]["style"] == "dropped"
    assert view["counts"]["kept"] == 1 and view["counts"]["dropped"] == 1
    values = [toggle["value"] for toggle in view["tabs"][1]["toggles"]]
    assert "accurate" in values and "missed" in values
    assert "kept" in values and "dropped" in values
    # The master layers: the tab's own layer on, the other off by default.
    gt_masters = {master["value"]: master["checked"]
                  for master in view["tabs"][0]["masters"]}
    result_masters = {master["value"]: master["checked"]
                      for master in view["tabs"][1]["masters"]}
    assert gt_masters == {"ground_truth": True, "output": False}
    assert result_masters == {"ground_truth": False, "output": True}
    # Per-image stats: real right/wrong numbers, never a null placeholder.
    assert view["stats"]["scored"] is True
    chips = {chip["key"]: chip["count"] for chip in view["stats"]["chips"]}
    assert chips["correct"] == "1" and chips["wrong"] == "0"
    assert chips["missed"] == "1"
    assert "1 correct · 0 wrong" in view["stats"]["text"]
    assert "1 missed" in view["stats"]["text"]


def test_build_match_view_without_canvas_lists_boxes_but_does_not_draw():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[entry([0, 0, 10, 10])],
        verify_rows=[], gold=_gold_read([("person", [0, 0, 10, 10])]))
    assert view["canvas"] is None
    assert view["ground_truth"][0]["rect"] is None
    assert view["result"][0]["rect"] is None
    assert view["missed"] == []
    assert any("not drawn" in note for note in view["notes"])


def test_build_match_view_gold_unavailable_is_a_sentence():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[], verify_rows=[],
        gold=outcomes.GoldRead([], {}, ["gold is missing"], False),
        source_size=(10, 10), canvas_size=(10, 10))
    assert "unavailable" in view["tabs"][0]["summary"]
    assert "unavailable" in view["tabs"][1]["summary"]


def test_build_match_view_tiling_is_a_toggle_off_by_default():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[],
        verify_rows=[], gold=_gold_read([]),
        source_size=(640, 480), canvas_size=(320, 240),
        tile_row={"frame": "f.jpg", "image_size": [640, 480],
                  "tile_size": 320, "overlap": 0.2,
                  "windows": [[0, 0, 320, 480], [320, 0, 320, 480]]})
    # Tiling windows are mapped into the canvas and offered as a layer.
    assert len(view["tiling"]) == 2
    assert view["tiling"][0]["width"] == 160
    for tab in view["tabs"]:
        toggle = next(entry for entry in tab["toggles"]
                      if entry["value"] == "tiling")
        assert toggle["checked"] is False
        assert toggle["count"] == 2


def test_match_stats_counts_correct_wrong_kinds_and_missed():
    counts = {"gold": 5, "proposed": 6, "accurate": 2, "position": 1,
              "class": 1, "extra": 1, "missed": 2, "unjudged": 1}
    stats = outcomes.match_stats(counts)
    assert stats["scored"] is True
    chips = {chip["key"]: chip["count"] for chip in stats["chips"]}
    assert chips == {"correct": "2", "wrong": "3", "position": "1",
                     "class": "1", "extra": "1", "missed": "2",
                     "unjudged": "1"}
    assert stats["text"] == "2 correct · 3 wrong · 2 missed · 1 not judged"


def test_match_stats_without_gold_has_no_numbers():
    stats = outcomes.match_stats({"accurate": 3}, gold_available=False)
    assert stats["scored"] is False
    assert stats["chips"] == []
    assert "unavailable" in stats["text"] and "not scored" in stats["text"]


def test_every_outcome_has_its_own_style():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg",
        predictions=[entry([0, 0, 10, 10]),                    # accurate
                     entry([205, 200, 215, 210]),               # position
                     entry([100, 100, 110, 110], cls="mixer"),  # class
                     entry([900, 900, 950, 950])],              # extra
        verify_rows=[verify([500, 500, 550, 550], decision="kept"),
                     verify([700, 700, 750, 750], decision="dropped",
                            reason="clear_negative")],
        gold=_gold_read([("person", [0, 0, 10, 10]),
                         ("person", [200, 200, 210, 210]),
                         ("telehandler", [100, 100, 110, 110])]),
        source_size=(1000, 1000), canvas_size=(1000, 1000))
    styles = [row["style"] for row in view["result"]]
    for style in ("accurate", "position", "class", "extra",
                  "kept", "dropped"):
        assert style in styles, (style, styles)
    # The same style vocabulary is the legend's.
    legend = {item["style"] for item in view["legend"]["items"]}
    assert set(styles) <= legend


def test_every_toggle_carries_its_swatch():
    """The legend is merged into the toggles: each one names its style."""
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[entry([0, 0, 10, 10])],
        verify_rows=[verify([0, 0, 10, 10])],
        gold=_gold_read([("person", [0, 0, 10, 10])]),
        source_size=(10, 10), canvas_size=(10, 10),
        tile_row={"frame": "f.jpg", "image_size": [10, 10],
                  "tile_size": 5, "overlap": 0.2,
                  "windows": [[0, 0, 5, 5]]})
    for tab in view["tabs"]:
        for toggle in tab["toggles"]:
            assert toggle["style"] == toggle["value"], toggle
        masters = {master["value"]: master["style"] for master in tab["masters"]}
        assert masters == {"ground_truth": "gold", "output": "output"}


def test_master_toggles_differ_per_tab():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[entry([0, 0, 10, 10])],
        verify_rows=[], gold=_gold_read([("person", [0, 0, 10, 10])]),
        source_size=(100, 100), canvas_size=(100, 100))
    for tab in view["tabs"]:
        masters = {master["value"]: master["checked"]
                   for master in tab["masters"]}
        own = "ground_truth" if tab["value"] == "ground_truth" else "output"
        other = "output" if own == "ground_truth" else "ground_truth"
        assert masters[own] is True and masters[other] is False, tab


# --- The stable overlay toggle model ----------------------------------------
# The owner asked why the accurate / wrong / missed tick boxes were removed.
# They were not removed on purpose: a category with count 0 had no toggle, and
# the ground-truth tab had none at all. The model is now one stable set.

TOGGLE_ORDER = ["accurate", "position", "class", "extra", "missed", "unjudged",
                "kept", "dropped"]


def test_every_layer_toggle_is_present_even_at_zero():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[], verify_rows=[],
        gold=_gold_read([]), source_size=(10, 10), canvas_size=(10, 10))
    for tab in view["tabs"]:
        toggles = [entry for entry in tab["toggles"] if entry["value"] != "tiling"]
        assert [entry["value"] for entry in toggles] == TOGGLE_ORDER, tab
        for entry in toggles:
            assert entry["count"] == 0, entry
            assert entry["disabled"] is True, entry


def test_missed_is_a_real_toggle_with_its_count():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg", predictions=[],
        verify_rows=[], gold=_gold_read([("person", [0, 0, 10, 10])]),
        source_size=(10, 10), canvas_size=(10, 10))
    assert view["counts"]["missed"] == 1
    for tab in view["tabs"]:
        missed = next(entry for entry in tab["toggles"]
                      if entry["value"] == "missed")
        assert missed["count"] == 1
        assert missed["disabled"] is False
        assert missed["attr"] == "category"


def test_both_tabs_offer_the_same_toggle_set():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg",
        predictions=[entry([0, 0, 10, 10]), entry([900, 900, 950, 950])],
        verify_rows=[verify([500, 500, 550, 550])],
        gold=_gold_read([("person", [0, 0, 10, 10])]),
        source_size=(1000, 1000), canvas_size=(1000, 1000),
        tile_row={"frame": "f.jpg", "image_size": [1000, 1000],
                  "tile_size": 500, "overlap": 0.2,
                  "windows": [[0, 0, 500, 500]]})
    first, second = view["tabs"]
    assert first["toggles"] == second["toggles"]
    values = [entry["value"] for entry in first["toggles"]]
    assert values[-1] == "tiling" and "missed" in values


def test_a_toggle_is_enabled_exactly_when_its_layer_has_boxes():
    view = outcomes.build_match_view(
        run_id="r", frame="f.jpg",
        predictions=[entry([0, 0, 10, 10])], verify_rows=[],
        gold=_gold_read([("person", [0, 0, 10, 10])]),
        source_size=(10, 10), canvas_size=(10, 10))
    toggles = {entry["value"]: entry for entry in view["tabs"][1]["toggles"]}
    assert toggles["accurate"]["disabled"] is False
    assert toggles["position"]["disabled"] is True
    assert toggles["kept"]["disabled"] is True
