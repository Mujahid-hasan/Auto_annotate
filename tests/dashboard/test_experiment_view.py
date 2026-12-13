"""Unit tests for the pure experiment identity, time and stage narrative."""

from datetime import timedelta, timezone

from dashboard import experiment_view as view

UTC6 = timezone(timedelta(hours=6))


# --- Time labels ------------------------------------------------------------

def test_time_label_converts_utc_to_the_reader_timezone():
    # The owner's example: a run started at 12:08Z is "6 p.m." at UTC+6.
    assert view.time_label("2026-12-11T12:08:37Z", UTC6) == \
        "11 Dec 2026, 6:08 p.m."


def test_time_label_handles_midnight_and_noon():
    assert view.time_label("2026-12-11T00:05:00Z", UTC6) == \
        "11 Dec 2026, 6:05 a.m."
    assert view.time_label("2026-12-11T18:00:00Z", UTC6) == \
        "12 Dec 2026, 12:00 a.m."


def test_time_label_missing_or_bad_is_a_sentence():
    assert view.time_label(None) == "time not recorded"
    assert view.time_label("") == "time not recorded"
    assert view.time_label("yesterday") == "time not recorded"
    assert view.time_label(1234) == "time not recorded"


# --- Grouping ---------------------------------------------------------------

def _run(run_id, arm, split, started, status="done", stages=(),
         experiment_id=None, scored=False, display=None):
    row = {"run_id": run_id, "arm": arm, "split": split,
           "started_at": started, "status": status, "stages": list(stages),
           "scored": scored,
           "display": display or {"started_at": view.time_label(started),
                                  "frames": "2/2", "elapsed": "00:10:00",
                                  "exit_code": "0"}}
    if experiment_id:
        row["experiment_id"] = experiment_id
    return row


def _record(experiment_id, label, date, split="pilot", legacy=()):
    return {"experiment_id": experiment_id, "label": label, "date": date,
            "split": split, "legacy_runs": list(legacy)}


def test_experiment_key_is_stable_and_url_safe():
    assert view.experiment_key("A5", "pilot") == "a5-pilot"
    assert view.experiment_key("A5", "pilot") == view.experiment_key("A5", "pilot")
    assert view.experiment_key("arm one", "pilot/sealed") == "arm-one-pilot-sealed"
    assert view.experiment_key(None, None) == "unknown-unknown"
    assert " " not in view.experiment_key("A 1", "x")


def test_group_runs_one_row_per_arm_and_split():
    runs = [
        _run("r-new-a5", "A5", "pilot", "2026-12-11T12:08:37Z",
             stages=["verify", "detect", "track"]),
        _run("r-old-a5", "A5", "pilot", "2026-12-11T11:17:26Z"),
        _run("r-a4", "A4", "pilot", "2026-12-11T08:35:21Z"),
        _run("r-a5-sealed", "A5", "sealed", "2026-12-10T09:00:00Z"),
    ]
    groups = view.group_runs(runs)
    assert [group["key"] for group in groups] == [
        "a5-pilot", "a4-pilot", "a5-sealed"]
    assert [group["run_count"] for group in groups] == [2, 1, 1]
    assert [run["run_id"] for run in groups[0]["runs"]] == ["r-new-a5", "r-old-a5"]
    # Newest run first, and only the group holding it is "current".
    assert [group["current"] for group in groups] == [True, False, False]
    assert groups[0]["latest_started_at"] == "2026-12-11T12:08:37Z"
    assert groups[0]["latest_status"] == "done"
    assert groups[0]["label"] == "A5 · pilot"


def test_group_runs_keeps_the_input_order_inside_a_group():
    runs = [_run("b", "A1", "pilot", "2026-12-10T10:00:00Z"),
            _run("a", "A1", "pilot", "2026-12-09T10:00:00Z")]
    group = view.group_runs(runs)[0]
    assert [run["run_id"] for run in group["runs"]] == ["b", "a"]


def test_group_runs_unions_stages_in_pipeline_order():
    runs = [_run("r1", "A5", "pilot", "2026-12-11T12:00:00Z",
                 stages=["fuse", "verify", "detect"]),
            _run("r2", "A5", "pilot", "2026-12-10T12:00:00Z",
                 stages=["track", "tile"])]
    group = view.group_runs(runs)[0]
    assert group["stages"] == ["tile", "detect", "verify", "track", "fuse"]
    assert group["stage_summary"] == "tile → detect → verify → track → fuse"


def test_group_runs_with_no_runs_is_empty():
    assert view.group_runs([]) == []


def test_group_runs_missing_fields_are_unknown_not_blank():
    group = view.group_runs([{"run_id": "x"}])[0]
    assert group["label"] == "Unknown arm · unknown split"
    assert group["latest_time"] == "time not recorded"
    assert group["stages"] == []


# --- The experiment tree ----------------------------------------------------

def test_date_label_reads_the_record_date_and_converts_timestamps():
    assert view.date_label("2026-12-13") == "13 Dec 2026"
    assert view.date_label("") == "date not recorded"
    assert view.date_label("not a date") == "date not recorded"
    # 18:00Z is midnight of the next day at UTC+6.
    assert view.date_label("2026-12-11T18:00:00Z", UTC6) == "12 Dec 2026"


def test_tree_without_records_keeps_the_legacy_groups():
    runs = [
        _run("r-new-a5", "A5", "pilot", "2026-12-11T12:08:37Z"),
        _run("r-old-a5", "A5", "pilot", "2026-12-11T11:17:26Z"),
        _run("r-a4", "A4", "pilot", "2026-12-11T08:35:21Z"),
        _run("r-a5-sealed", "A5", "sealed", "2026-12-10T09:00:00Z"),
    ]
    tree = view.build_experiment_tree([], runs)
    assert [entry["experiment_id"] for entry in tree["experiments"]] == [
        "a5-pilot", "a4-pilot", "a5-sealed"]
    assert tree["experiments"][0]["label"] == "A5 · pilot"
    assert tree["experiments"][0]["arm_count"] == 1
    assert tree["unassigned"] == {"run_count": 0, "runs": []}


def test_tree_groups_runs_by_the_registry_record():
    records = [
        _record("exp-20261212-1", "Experiment 3", "2026-12-12",
                legacy=["r1", "r2"]),
        _record("exp-20261211-1", "Experiment 2", "2026-12-11", legacy=["r3"]),
    ]
    runs = [
        _run("r2", "A4", "pilot", "2026-12-12T01:00:00Z"),
        _run("r1", "A4", "pilot", "2026-12-12T00:00:00Z"),
        _run("r3", "A1", "pilot", "2026-12-11T10:00:00Z"),
    ]
    tree = view.build_experiment_tree(records, runs)
    assert [entry["label"] for entry in tree["experiments"]] == [
        "Experiment 3", "Experiment 2"]
    newest = tree["experiments"][0]
    assert newest["experiment_id"] == "exp-20261212-1"
    assert newest["date_label"] == "12 Dec 2026"
    assert newest["run_count"] == 2 and newest["arm_count"] == 1
    arm = newest["arms"][0]
    assert arm["show_versions"] is True
    assert [version["run_id"] for version in arm["versions"]] == ["r1", "r2"]
    assert [version["label"] for version in arm["versions"]] == [
        "A4 v1", "A4 v2"]
    older = tree["experiments"][1]["arms"][0]
    assert older["show_versions"] is False
    assert older["versions"][0]["label"] == "A1"


def test_tree_run_experiment_id_wins_over_legacy_membership():
    records = [_record("exp-1", "Experiment 1", "2026-12-10", legacy=["r1"]),
               _record("exp-2", "Experiment 2", "2026-12-11", legacy=[])]
    runs = [_run("r1", "A1", "pilot", "2026-12-10T10:00:00Z",
                 experiment_id="exp-2")]
    tree = view.build_experiment_tree(records, runs)
    by_label = {entry["label"]: entry for entry in tree["experiments"]}
    assert by_label["Experiment 1"]["run_count"] == 0
    assert by_label["Experiment 2"]["run_count"] == 1


def test_tree_dangling_experiment_id_is_kept_with_a_missing_record_flag():
    runs = [_run("r9", "A2", "pilot", "2026-12-12T09:00:00Z",
                 experiment_id="exp-20991231-9")]
    tree = view.build_experiment_tree(
        [_record("exp-1", "Experiment 1", "2026-12-01")], runs)
    by_id = {entry["experiment_id"]: entry for entry in tree["experiments"]}
    assert by_id["exp-1"]["record_missing"] is False
    assert by_id["exp-1"]["run_count"] == 0
    dangling = by_id["exp-20991231-9"]
    assert dangling["record_missing"] is True
    assert dangling["run_count"] == 1


def test_tree_duplicate_legacy_run_keeps_the_first_record():
    records = [_record("exp-b", "Experiment B", "2026-12-11", legacy=["r1"]),
               _record("exp-a", "Experiment A", "2026-12-10", legacy=["r1"])]
    runs = [_run("r1", "A1", "pilot", "2026-12-10T10:00:00Z")]
    tree = view.build_experiment_tree(records, runs)
    by_id = {entry["experiment_id"]: entry for entry in tree["experiments"]}
    assert by_id["exp-a"]["run_count"] == 1
    assert by_id["exp-b"]["run_count"] == 0


def test_tree_arm_order_is_natural_and_versions_need_more_than_one_run():
    records = [_record("exp-1", "Experiment 1", "2026-12-10",
                       legacy=["r-a10", "r-a2"])]
    runs = [_run("r-a10", "A10", "pilot", "2026-12-10T10:00:00Z"),
            _run("r-a2", "A2", "pilot", "2026-12-10T11:00:00Z")]
    entry = view.build_experiment_tree(records, runs)["experiments"][0]
    assert [arm["arm"] for arm in entry["arms"]] == ["A2", "A10"]
    assert all(not arm["show_versions"] for arm in entry["arms"])


def test_tree_versions_without_a_time_sort_last():
    records = [_record("exp-1", "Experiment 1", "2026-12-12",
                       legacy=["unknown-time", "r1"])]
    runs = [{"run_id": "unknown-time", "arm": "A4", "split": "pilot",
             "status": "done", "display": {}},
            _run("r1", "A4", "pilot", "2026-12-12T00:00:00Z")]
    arm = view.build_experiment_tree(records, runs)["experiments"][0]["arms"][0]
    assert [version["run_id"] for version in arm["versions"]] == [
        "r1", "unknown-time"]


def test_experiment_block_finds_the_version_and_its_neighbours():
    records = [_record("exp-1", "Experiment 1", "2026-12-12",
                       legacy=["r1", "r2", "r3"])]
    runs = [_run("r1", "A4", "pilot", "2026-12-12T00:00:00Z"),
            _run("r2", "A4", "pilot", "2026-12-12T01:00:00Z"),
            _run("r3", "A4", "pilot", "2026-12-12T02:00:00Z")]
    tree = view.build_experiment_tree(records, runs)
    middle = view.experiment_block("r2", tree)
    assert middle["version"] == 2 and middle["version_label"] == "A4 v2"
    assert middle["prev_run_id"] == "r1" and middle["next_run_id"] == "r3"
    assert view.experiment_block("r1", tree)["prev_run_id"] is None
    assert view.experiment_block("nope", tree) is None


def test_ordered_stages_puts_unknown_names_last_in_their_order():
    assert view.ordered_stages(["z_stage", "verify", "tile", "a_stage"]) == [
        "tile", "verify", "z_stage", "a_stage"]


def test_stage_chain_empty():
    assert view.stage_chain([]) == ""


# --- Purpose ----------------------------------------------------------------

def test_purpose_line_joins_the_recorded_stages():
    assert view.purpose_line(["detect", "verify"]) == (
        "This experiment detects objects and verifies each box with the VLM.")
    assert view.purpose_line(["tighten"]) == \
        "This experiment tightens each box."


def test_purpose_line_without_stages_is_honest():
    assert "not recorded" in view.purpose_line([])


# --- Sidecar summaries -------------------------------------------------------

def test_summarize_tiles_counts_frames_and_windows():
    rows = [
        {"frame": "a", "tile_size": 640, "overlap": 0.25,
         "windows": [[0, 0, 640, 640], [1, 1, 10, 10]]},
        {"frame": "b", "tile_size": 640, "overlap": 0.25, "windows": []},
        {"frame": "c", "tile_size": 1024, "overlap": 0.1, "windows": [[0, 0, 1, 1]]},
    ]
    summary = view.summarize_tiles(rows)
    assert summary == {"tile_sizes": [640, 1024], "overlaps": [0.1, 0.25],
                       "frames": 3, "windows": 3}


def test_summarize_tiles_none_without_rows():
    assert view.summarize_tiles([]) is None
    assert view.summarize_tiles(None) is None


def test_summarize_verify_counts_decisions_and_reasons():
    rows = [{"decision": "kept", "reason": "yes"},
            {"decision": "kept", "reason": "yes"},
            {"decision": "dropped", "reason": "clear_negative"},
            {"decision": "kept", "reason": "score_gate"}]
    summary = view.summarize_verify(rows)
    assert summary["boxes"] == 4
    assert summary["kept"] == 3 and summary["dropped"] == 1
    assert summary["reasons"] == [("yes", 2), ("clear_negative", 1),
                                  ("score_gate", 1)]


def test_summarize_verify_none_without_rows():
    assert view.summarize_verify([]) is None


# --- The staged narrative ---------------------------------------------------

def test_build_stage_view_describes_every_stage_in_pipeline_order():
    built = view.build_stage_view()
    assert built["stages"] == []
    assert [row["name"] for row in built["missing"]] == list(view.STAGE_ORDER)
    assert built["missing_text"].startswith("Not recorded in this run:")
    assert "Tile" in built["missing_text"]


def test_build_stage_view_keeps_only_recorded_stages_first():
    built = view.build_stage_view(
        stage_ms={"verify": 12000, "tile": 240}, frames=6,
        last_stages=[{"stage": "detect", "in": "4", "out": "2",
                      "detail": "candidates 9", "ms": "410 ms"}])
    assert [row["name"] for row in built["stages"]] == [
        "tile", "detect", "verify"]
    assert [row["name"] for row in built["missing"]] == [
        "nms", "tighten", "find_all", "merge", "track", "fuse"]
    verify = next(row for row in built["stages"] if row["name"] == "verify")
    assert "Time: 12.0 s" in verify["settings"]
    assert "Per frame: 2.0 s" in verify["settings"]
    detect = next(row for row in built["stages"] if row["name"] == "detect")
    assert "Last frame: 4 in → 2 out · candidates 9 · 410 ms" in detect["settings"]


def test_build_stage_view_tile_settings_come_from_the_real_rows():
    tiles = [{"frame": "a", "tile_size": 640, "overlap": 0.25,
              "image_size": [1280, 960],
              "windows": [[0, 0, 640, 480], [640, 0, 640, 480]]}]
    built = view.build_stage_view(tiles=tiles)
    tile = built["stages"][0]
    assert tile["name"] == "tile"
    assert tile["state"] == "recorded"
    assert "Tile 640 px" in tile["settings"]
    assert "Overlap 25%" in tile["settings"]
    assert "1 frame tiled · 2 windows" in tile["settings"]
    assert tile["preview"]["kind"] == "tiles"
    assert tile["preview"]["windows"] == [[0, 0, 640, 480], [640, 0, 640, 480]]
    assert tile["definition"]["source"] == "docs/experiments/run-sidecars.md"


def test_build_stage_view_verify_settings_and_definitions():
    verify = [{"frame": "a", "class": "person", "decision": "kept",
               "reason": "yes"},
              {"frame": "a", "class": "person", "decision": "dropped",
               "reason": "clear_negative"}]
    definitions = [{"class": "person", "label": "Person",
                    "file": "discriminators_person.yaml",
                    "feature_question": "1. human_feature_visible?",
                    "rule_text": "Requires all of: human_feature_visible.",
                    "labels": ["person"], "sharpened": "", "note": ""}]
    built = view.build_stage_view(verify=verify, definitions=definitions,
                                  services={"vlm": "http://vlm:9013"})
    entry = next(row for row in built["stages"] if row["name"] == "verify")
    assert "2 boxes · 1 kept · 1 dropped" in entry["settings"]
    assert "Reasons: clear_negative 1 · yes 1" in entry["settings"]
    assert "Service vlm: http://vlm:9013" in entry["settings"]
    assert entry["preview"]["items"] == [
        {"label": "kept", "value": "1"}, {"label": "dropped", "value": "1"}]
    assert entry["definition"]["text"]
    [person] = entry["definition"]["classes"]
    assert person["class"] == "person"
    assert any("human_feature_visible" in line for line in person["lines"])


def test_build_stage_view_definitions_only_for_documented_stages():
    built = view.build_stage_view(stage_ms={"detect": 1000})
    detect = built["stages"][0]
    assert detect["definition"] is None


def test_build_stage_view_ignores_corrupt_values():
    built = view.build_stage_view(stage_ms={"detect": -5, "verify": "x",
                                            "fuse": True})
    assert built["stages"] == []


def test_time_text_units():
    assert view._time_text(0.011) == "11 ms"
    assert view._time_text(8.25) == "8.2 s"
    assert view._time_text(90) == "1.5 min"
    assert view._time_text(7200) == "2.0 h"
    assert view._time_text(None) == ""
    assert view._time_text(-1) == ""


# --- Frame gallery ----------------------------------------------------------

def test_gallery_labels_every_manifest_frame_in_order():
    gallery = view.build_frame_gallery(["a.jpg", "b.jpg", "c.jpg"],
                                       selected="b.jpg")
    assert gallery["count"] == 3
    assert [item["label"] for item in gallery["items"]] == [
        "Frame 1", "Frame 2", "Frame 3"]
    assert [item["frame"] for item in gallery["items"]] == [
        "a.jpg", "b.jpg", "c.jpg"]
    assert [item["selected"] for item in gallery["items"]] == [
        False, True, False]
    assert gallery["selected"] == "b.jpg"
    assert gallery["note"] == ""


def test_gallery_selection_falls_back_to_the_first_frame():
    gallery = view.build_frame_gallery(["a.jpg", "b.jpg"], selected="not-there")
    assert gallery["items"][0]["selected"] is True
    assert gallery["selected"] == "a.jpg"


def test_gallery_marks_unservable_frames_and_counts_them():
    gallery = view.build_frame_gallery(
        ["a.jpg", "b.jpg", "c.jpg"], servable={"a.jpg": True, "b.jpg": False,
                                              "c.jpg": True})
    assert [item["servable"] for item in gallery["items"]] == [
        True, False, True]
    assert gallery["note"] == ("1 of 3 frames have no servable image; "
                               "their tile says so.")


def test_gallery_without_frames_is_a_sentence():
    gallery = view.build_frame_gallery([])
    assert gallery["count"] == 0 and gallery["items"] == []
    assert "no result images" in gallery["note"]


# --- Stage strip ------------------------------------------------------------

def _strip():
    return view.build_stage_tabs(
        stage_ms={"detect": 1990440.391, "verify": 49170.279},
        last_stages=[
            {"stage": "detect", "in": "0", "out": "41",
             "detail": "below_conf 0", "ms": "82 ms"},
            {"stage": "verify", "in": "33", "out": "30",
             "detail": "accepted 2", "ms": "21.5 s"},
            {"stage": "fuse", "in": "30", "out": "30",
             "detail": "merged 0", "ms": "0 ms"},
        ],
        frame="a.jpg",
        tile_row={"frame": "a.jpg", "image_size": [640, 480],
                  "tile_size": 320, "overlap": 0.2,
                  "windows": [[0, 0, 320, 480], [320, 0, 320, 480]]},
        verify_rows=[{"decision": "kept"}, {"decision": "dropped"}],
        predictions=[{"box_xyxy": [0, 0, 1, 1]}] * 3)


def test_stage_tabs_are_in_pipeline_order_and_name_every_purpose():
    strip = _strip()
    assert [stage["name"] for stage in strip["stages"]] == list(view.STAGE_ORDER)
    assert all(stage["what"].strip() for stage in strip["stages"])
    assert strip["order_text"].startswith("tile → detect → nms")
    assert "merge" in strip["order_text"] and "fuse" in strip["order_text"]


def test_stage_tabs_show_real_output_per_frame():
    stages = {stage["name"]: stage for stage in _strip()["stages"]}
    tile = stages["tile"]
    assert tile["state"] == "recorded"
    assert "2 windows on this frame · 640×480 frame · 320 px tile · 20% overlap" in tile["lines"]
    assert tile["layers"] == ["tiling"]
    detect = stages["detect"]
    assert "Time in this run: 33.2 min" in detect["lines"]
    assert "Last frame: 0 in → 41 out · below_conf 0 · 82 ms" in detect["lines"]
    assert detect["layers"] == []
    assert detect["tab"] == ""
    verify = stages["verify"]
    assert "2 boxes on this frame · 1 kept · 1 dropped" in verify["lines"]
    assert verify["layers"] == ["kept", "dropped"] and verify["tab"] == "result"
    fuse = stages["fuse"]
    assert "3 final boxes on this frame" in fuse["lines"]
    assert fuse["layers"] == ["result"] and fuse["tab"] == "result"
    assert _strip()["default"] == "tile"


def test_stage_tabs_not_recorded_is_explicit():
    stages = {stage["name"]: stage for stage in _strip()["stages"]}
    for name in ("nms", "tighten", "find_all", "merge", "track"):
        stage = stages[name]
        assert stage["state"] == "not recorded", name
        assert stage["state_label"] == "Not recorded"
        assert stage["note"] == ("No output was recorded for this stage in "
                                 "this run.")


def test_stage_tabs_counts_only_stage_says_no_image_exists():
    stages = {stage["name"]: stage for stage in _strip()["stages"]}
    assert "no per-stage image" in stages["detect"]["note"]
    assert "drawn" in stages["verify"]["note"]


def test_stage_tabs_without_any_record_defaults_to_the_first_documented_stage():
    strip = view.build_stage_tabs()
    assert strip["default"] == "tile"
    assert all(stage["state"] == "not recorded" for stage in strip["stages"])


def test_merge_is_a_documented_stage():
    assert "merge" in view.STAGE_ORDER
    assert view.STAGE_INFO["merge"][1].strip()
    assert view.STAGE_VERB["merge"]


# --- Scored result ----------------------------------------------------------

def test_scored_result_formats_the_recorded_numbers():
    result = view.scored_result({
        "micro": {"f1": 0.84, "precision": 0.88, "recall": 0.8},
        "mean_iou": 0.71,
        "tightness": {"median": 1.02, "in_range_share": 0.93},
        "per_class": {"person": {"precision": 0.9, "recall": 0.8, "f1": 0.85}},
    })
    assert result["recorded"] is True
    assert result["note"] == ""
    assert result["lines"][0] == "Micro-F1 84% (precision 88%, recall 80%)"
    assert "Mean IoU 71%" in result["lines"]
    assert "Tightness: median 1.02, in range 93%" in result["lines"]
    assert "Person: precision 90%, recall 80%, f1 85%" in result["lines"]


def test_scored_result_without_results_is_not_recorded():
    result = view.scored_result(None)
    assert result == {
        "recorded": False, "lines": [],
        "note": "This run has not been scored yet: no results.json was recorded."}


def test_scored_result_ignores_corrupt_values():
    result = view.scored_result({"micro": {"f1": "high"},
                                 "mean_iou": -1, "tightness": {"median": True},
                                 "per_class": {"person": {"precision": 2}}})
    assert result["recorded"] is False
    assert result["lines"] == []
    assert result["note"] == "results.json records no scored numbers."
