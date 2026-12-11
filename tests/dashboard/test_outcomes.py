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
