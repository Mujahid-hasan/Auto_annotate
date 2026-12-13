"""Unit tests for the Runs view and run report (dashboard/runs.py).

Every derivation rule, every formatter and every state the two pages render is
proven here: run identity and pairing, the fixed status vocabulary, filters,
empty states, metrics with deltas, charts only when they have data, artifacts,
log levels and the export rows. The browser check only proves the rendering.
"""

import json

import pytest

from dashboard import runs

NOW = "2026-12-10T08:00:00+00:00"


def event(ts, **fields):
    return {"ts": ts, **fields}


def start(ts, result="ok", sha="a" * 64):
    return event(ts, action="execute", target="start_annotate", result=result,
                 preview_sha256=sha, argv=["powershell", "-TaskName", "annotate_full"])


def stop(ts, result="ok", action="stop_annotate"):
    return event(ts, action="execute", target=action, result=result)


def infer(ts, rows=12, status="ok", target="crop"):
    return event(ts, action="infer", target=target, status=status, rows=rows,
                 model="qwen3-vl-verification")


def export(ts, rows=9, destination="reports/exports/infer-abc.json", status="ok"):
    return event(ts, action="export", status=status, source="infer", format="json",
                 rows=rows, destination=destination)


def propose(ts, result="ok", out="reports/annotation/telehandler/raw_x.jsonl"):
    return event(ts, action="workflow_execute", target="propose", result=result,
                 argv=["python", "propose.py", "--dataset", "telehandler",
                       "--frames", "20", "--out", out])


def build(events, now=NOW, job_running=False):
    return runs.build_runs(events, now_ts=now, job_running=job_running)


# --- which events are runs --------------------------------------------------

def test_only_executed_events_become_runs_in_both_recorded_shapes():
    events = [
        event("2026-12-10T07:00:00+00:00", action="preview", target="start_annotate"),
        start("2026-12-10T07:00:05+00:00"),
        event("2026-12-10T07:01:00+00:00", action="preview", target="gpu_status_bigbeast"),
        event("2026-12-10T07:02:00+00:00", action="execute", target="gpu_status_bigbeast",
              result="ok"),
        event("2026-12-10T07:03:00+00:00", action="host_connect", target="bigbeast"),
        event("2026-12-10T07:04:00+00:00", action="gpu_select", target="bigbeast:1",
              result="ok"),
        event("2026-12-10T07:05:00+00:00", action="gold_progress_save", result="ok"),
        # Legacy direct-action shape older event files wrote.
        event("2026-12-10T07:06:00+00:00", action="release_gpu", result="ok"),
        propose("2026-12-10T07:07:00+00:00"),
        infer("2026-12-10T07:08:00+00:00"),
        export("2026-12-10T07:09:00+00:00"),
    ]
    found = build(events)
    assert [run["workflow"] for run in found] == [
        "export", "inference", "annotation", "annotation"]
    # GPU probes, host connects, selections and gold saves are not runs.
    assert all("gpu_status" not in json.dumps(run["events"][0]["raw"])
               for run in found)


def test_rows_without_a_usable_timestamp_are_skipped_not_dated():
    events = [{"action": "execute", "target": "start_annotate", "result": "ok"},
              event("not a date", action="infer", status="ok"),
              infer("2026-12-10T07:08:00+00:00")]
    found = build(events)
    assert len(found) == 1 and found[0]["workflow"] == "inference"


def test_naive_timestamps_are_read_as_utc():
    found = build([infer("2026-12-10T07:08:00")])
    assert found[0]["started"].isoformat() == "2026-12-10T07:08:00+00:00"


# --- pairing ----------------------------------------------------------------

def test_start_then_stop_is_one_succeeded_run_with_a_duration():
    found = build([start("2026-12-10T07:00:00+00:00"),
                   stop("2026-12-10T07:04:00+00:00")])
    assert len(found) == 1
    run = found[0]
    assert run["status"] == "succeeded"
    assert run["ended"].isoformat() == "2026-12-10T07:04:00+00:00"
    assert runs._run_duration(run, runs.parse_ts(NOW)) == 240


def test_cancel_closes_a_run_as_cancelled():
    found = build([start("2026-12-10T07:00:00+00:00"),
                   stop("2026-12-10T07:04:00+00:00", action="cancel")])
    assert found[0]["status"] == "cancelled"


def test_a_failed_event_inside_a_run_wins_over_its_close():
    found = build([start("2026-12-10T07:00:00+00:00"),
                   stop("2026-12-10T07:04:00+00:00", result="failed")])
    assert found[0]["status"] == "failed"
    assert found[0]["ended"].isoformat() == "2026-12-10T07:04:00+00:00"


def test_another_workflow_event_is_its_own_run_not_part_of_the_open_one():
    found = build([start("2026-12-10T07:00:00+00:00"),
                   event("2026-12-10T07:02:00+00:00", action="infer",
                         status="backend_error"),
                   stop("2026-12-10T07:04:00+00:00")])
    annotation = [run for run in found if run["workflow"] == "annotation"][0]
    inference = [run for run in found if run["workflow"] == "inference"][0]
    assert annotation["status"] == "succeeded"
    assert inference["status"] == "failed"


def test_a_start_that_failed_is_a_finished_failed_run():
    found = build([start("2026-12-10T07:00:00+00:00", result="failed")])
    assert len(found) == 1 and found[0]["status"] == "failed"
    assert found[0]["ended"] == found[0]["started"]


def test_a_new_start_supersedes_an_open_run_as_stale():
    found = build([start("2026-12-10T07:00:00+00:00"),
                   start("2026-12-10T07:30:00+00:00")], job_running=True)
    assert [run["status"] for run in found] == ["running", "stale"]


def test_an_open_run_is_running_only_while_the_job_really_is():
    events = [start("2026-12-10T07:00:00+00:00")]
    assert build(events, job_running=True)[0]["status"] == "running"
    assert build(events, job_running=False)[0]["status"] == "stale"
    # A start in the future (clock skew) is never claimed as running.
    future = [start("2026-12-10T09:00:00+00:00")]
    assert build(future, job_running=True)[0]["status"] == "stale"


def test_a_stop_without_a_start_stays_as_its_own_run():
    found = build([stop("2026-12-10T07:00:00+00:00")])
    assert len(found) == 1 and found[0]["status"] == "succeeded"
    assert found[0]["events"][0]["action"] == "stop_annotate"


def test_single_event_runs_are_finished_when_they_happen():
    for row, workflow, status in (
            (infer("2026-12-10T07:01:00+00:00"), "inference", "succeeded"),
            (infer("2026-12-10T07:02:00+00:00", status="backend_error"),
             "inference", "failed"),
            (export("2026-12-10T07:03:00+00:00"), "export", "succeeded"),
            (export("2026-12-10T07:04:00+00:00", status="error"), "export", "failed"),
            (propose("2026-12-10T07:05:00+00:00", result="refused"), "annotation", "failed")):
        run = build([row])[0]
        assert run["workflow"] == workflow and run["status"] == status
        assert run["ended"] == run["started"]


def test_runs_are_newest_first():
    found = build([infer("2026-12-10T07:01:00+00:00"),
                   export("2026-12-10T07:02:00+00:00"),
                   propose("2026-12-10T07:03:00+00:00")])
    assert [run["started"] for run in found] == sorted(
        [run["started"] for run in found], reverse=True)


# --- identity ---------------------------------------------------------------

def test_run_id_is_short_human_and_deterministic():
    run = build([infer("2026-12-10T07:01:00+00:00")])[0]
    assert run["id"].startswith("IN-2026-12-10-")
    assert len(run["id"].split("-")[-1]) == 4
    again = build([infer("2026-12-10T07:01:00+00:00")])[0]
    assert again["id"] == run["id"]


def test_appending_an_end_event_never_changes_the_id():
    started = start("2026-12-10T07:00:00+00:00")
    open_run = build([started])[0]
    closed_run = build([started, stop("2026-12-10T07:04:00+00:00")])[0]
    assert open_run["id"] == closed_run["id"]


def test_two_runs_with_the_same_start_get_distinct_ids():
    same = "2026-12-10T07:00:00+00:00"
    found = build([infer(same), infer(same)])
    assert len(found) == 2 and found[0]["id"] != found[1]["id"]


def test_workflow_prefixes_are_stable_words():
    assert runs.PREFIXES == {"annotation": "AN", "crop-verification": "CV",
                             "inference": "IN", "export": "EX"}


# --- key numbers ------------------------------------------------------------

def test_key_numbers_come_only_from_recorded_values():
    verify = event("2026-12-10T07:01:00+00:00", action="workflow_execute",
                   target="verify_crops", result="ok",
                   summary={"agreement_rate": 0.825, "rows": [{"a": 1}, {"a": 2}]})
    run = build([verify])[0]
    assert runs.run_numbers(run) == [
        {"label": "Agreement", "value": "82.5%"},
        {"label": "Crops", "value": "2"}]
    assert runs.run_numbers(build([infer("2026-12-10T07:02:00+00:00")])[0]) == [
        {"label": "Rows", "value": "12"}]
    assert runs.run_numbers(build([start("2026-12-10T07:03:00+00:00")])[0]) == []


def test_key_numbers_omit_unmeasured_agreement():
    verify = event("2026-12-10T07:01:00+00:00", action="workflow_execute",
                   target="verify_crops", result="ok",
                   summary={"agreement_rate": None, "rows": []})
    assert runs.run_numbers(build([verify])[0]) == []


# --- artifacts --------------------------------------------------------------

def test_output_paths_come_from_the_run_itself():
    run = build([propose("2026-12-10T07:05:00+00:00"),
                 export("2026-12-10T07:09:00+00:00")])[0]
    assert run["output_paths"] == ["reports/exports/infer-abc.json"]
    propose_run = build([propose("2026-12-10T07:05:00+00:00")])[0]
    assert propose_run["output_paths"] == [
        "reports/annotation/telehandler/raw_x.jsonl"]


def test_artifacts_count_the_log_always_and_outputs_only_when_they_exist():
    run = build([propose("2026-12-10T07:05:00+00:00")])[0]
    missing = runs.collect_artifacts(run, file_size=lambda path: None)
    assert [artifact["kind"] for artifact in missing] == ["log"]
    assert missing[0]["download"].endswith("/artifacts/log")
    present = runs.collect_artifacts(run, file_size=lambda path: 2048)
    assert [artifact["kind"] for artifact in present] == ["log", "output"]
    assert present[1]["size_label"] == "2.0 KB"
    indicator = runs.artifact_indicator(run, file_size=lambda path: 2048)
    assert indicator["count"] == 2 and indicator["label"] == "2 files"
    assert indicator["kinds"] == ["log", "output"]


def test_artifact_path_is_re_derived_and_contained(monkeypatch, tmp_path):
    root = tmp_path / "reports"
    root.mkdir()
    inside = root / "out.jsonl"
    inside.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(runs.settings, "ALLOWED_ROOTS", (root,))
    run = build([propose("2026-12-10T07:05:00+00:00", out=str(inside))])[0]
    assert runs.artifact_path(run, "output-0") == inside.resolve()
    assert runs.artifact_path(run, "output-1") is None
    assert runs.artifact_path(run, "log") is None
    outside = tmp_path / "secret.txt"
    outside.write_text("x", encoding="utf-8")
    escaped = build([propose("2026-12-10T07:06:00+00:00", out=str(outside))])[0]
    assert runs.artifact_path(escaped, "output-0") is None


def test_log_text_is_the_run_events_as_jsonl():
    run = build([infer("2026-12-10T07:01:00+00:00")])[0]
    lines = runs.log_text(run).splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["action"] == "infer"


# --- filters ----------------------------------------------------------------

def test_normalize_filters_validates_and_defaults():
    assert runs.normalize_filters({}) == {
        "range": "24h", "workflow": "", "status": "", "q": ""}
    assert runs.normalize_filters({"range": "all", "workflow": "annotation",
                                   "status": "failed", "q": " AN "})["q"] == "AN"
    for bad in ({"range": "2h"}, {"workflow": "nope"}, {"status": "weird"}):
        with pytest.raises(ValueError):
            runs.normalize_filters(bad)


def test_filter_runs_applies_range_workflow_status_and_search():
    old = infer("2026-12-01T07:00:00+00:00", target="full")
    fresh = infer("2026-12-10T07:00:00+00:00")
    failed = export("2026-12-10T07:10:00+00:00", status="error",
                    destination="reports/exports/broken.json")
    all_runs = build([old, fresh, failed])
    base = runs.normalize_filters({})
    assert [run["workflow"] for run in runs.filter_runs(all_runs, base, NOW)] == [
        "export", "inference"]
    assert len(runs.filter_runs(all_runs, runs.normalize_filters({"range": "all"}),
                               NOW)) == 3
    assert [run["workflow"] for run in runs.filter_runs(
        all_runs, runs.normalize_filters({"workflow": "inference"}), NOW)] == [
        "inference"]
    assert len(runs.filter_runs(all_runs, runs.normalize_filters(
        {"status": "failed"}), NOW)) == 1
    assert [run["workflow"] for run in runs.filter_runs(
        all_runs, runs.normalize_filters({"q": "broken"}), NOW)] == ["export"]
    by_id = all_runs[0]["id"].lower()
    assert len(runs.filter_runs(all_runs, runs.normalize_filters({"q": by_id}), NOW)) == 1
    assert runs.filter_runs(all_runs, runs.normalize_filters({"q": "zzz"}), NOW) == []


# --- the list page ----------------------------------------------------------

def test_runs_page_empty_state_teaches_what_why_and_the_action():
    view = runs.runs_page([], now_ts=NOW)
    assert view["runs"] == [] and view["total"] == 0
    empty = view["empty"]
    assert empty["title"] == "No runs recorded yet"
    assert "one workflow execution" in empty["what"]
    assert empty["why"]
    # One action: the other path is the nav.
    assert [action["href"] for action in empty["actions"]] == ["/controls"]
    assert view["filters"]["range"]["value"] == "24h"
    assert view["range_label"] == "Showing the last 24 hours"
    assert view["legend_title"] == "Status meanings"
    assert view["status_legend"].startswith("Running:")


def test_runs_page_says_how_many_runs_the_range_hides():
    view = runs.runs_page([infer("2026-12-01T07:00:00+00:00"),
                           infer("2026-12-02T07:00:00+00:00")], now_ts=NOW)
    assert view["runs"] == [] and view["total"] == 2 and view["in_range"] == 0
    empty = view["empty"]
    assert empty["title"] == "No runs in the last 24 hours"
    assert "2 runs recorded outside this range" in empty["why"]
    assert empty["actions"][0]["href"] == "/runs?range=all"


def test_runs_page_filter_empty_state_offers_clearing():
    events = [infer("2026-12-10T07:00:00+00:00")]
    view = runs.runs_page(events, {"workflow": "export"}, now_ts=NOW)
    assert view["empty"]["title"] == "No runs match these filters"
    assert view["empty"]["actions"][0] == {"label": "Clear filters",
                                          "href": "/runs?range=24h"}


def test_run_row_carries_the_six_columns_and_keeps_filters_in_its_link():
    events = [infer("2026-12-10T07:00:00+00:00")]
    view = runs.runs_page(events, {"status": "succeeded", "q": "IN-"}, now_ts=NOW)
    row = view["runs"][0]
    for key in ("id", "workflow_label", "when_label", "started_label",
                "duration_label", "status_label", "numbers", "artifacts", "href"):
        assert row.get(key) is not None, key
    assert "status=succeeded" in row["href"] and "q=IN-" in row["href"]
    assert "run=" + row["id"] in row["href"]
    assert row["status_label"] == "Succeeded"
    assert row["when_label"] == "1 h ago"


def test_running_row_says_how_long_it_has_been_running():
    view = runs.runs_page([start("2026-12-10T07:00:00+00:00")], now_ts=NOW,
                          job_running=True)
    row = view["runs"][0]
    assert row["status_label"] == "Running"
    assert row["duration_label"] == "for 1 h"


def test_stale_row_never_invents_a_duration():
    view = runs.runs_page([start("2026-12-10T07:00:00+00:00")], now_ts=NOW)
    assert view["runs"][0]["status_label"] == "Stale"
    assert view["runs"][0]["duration_label"] == "No end recorded"


# --- the report -------------------------------------------------------------

def test_report_header_states_times_duration_and_how_it_started():
    events = [event("2026-12-10T06:59:00+00:00", action="preview",
                    target="start_annotate", preview_sha256="a" * 64),
              start("2026-12-10T07:00:00+00:00"),
              stop("2026-12-10T07:04:00+00:00")]
    all_runs = build(events)
    report = runs.run_report(all_runs[0], all_runs, now_ts=NOW)
    header = report["run"]
    facts = {fact["key"]: fact["value"] for fact in header["facts"]}
    assert header["id"] == all_runs[0]["id"]
    assert header["status_label"] == "Succeeded"
    assert facts["Started"] == "2026-12-10 07:00 UTC"
    assert facts["Ended"] == "2026-12-10 07:04 UTC"
    assert facts["Duration"] == "4 min"
    assert facts["Started by"] == "Requested from the dashboard"
    assert facts["Last event"] == "56 min ago"


def test_report_header_without_a_preview_says_only_what_the_log_knows():
    all_runs = build([infer("2026-12-10T07:00:00+00:00")])
    facts = {fact["key"]: fact["value"]
             for fact in runs.run_report(all_runs[0], all_runs, now_ts=NOW)["run"]["facts"]}
    assert facts["Started by"] == "Recorded in the audit log"
    assert facts["Ended"] == "2026-12-10 07:00 UTC"


def test_report_inputs_are_a_readable_summary_not_the_raw_form():
    control = build([start("2026-12-10T07:00:00+00:00")])[0]
    assert runs.input_rows(control) == [{"key": "Scheduled task",
                                         "value": "annotate_full"}]
    proposal = build([propose("2026-12-10T07:05:00+00:00")])[0]
    keys = [row["key"] for row in runs.input_rows(proposal)]
    assert keys == ["Dataset", "Frames", "Output"]
    crop = build([infer("2026-12-10T07:06:00+00:00", target="full")])[0]
    assert runs.input_rows(crop) == [
        {"key": "Target", "value": "Full image"},
        {"key": "Model", "value": "qwen3-vl-verification"}]
    exported = build([export("2026-12-10T07:07:00+00:00")])[0]
    assert runs.input_rows(exported) == [
        {"key": "Source", "value": "Infer"}, {"key": "Format", "value": "JSON"}]


def test_report_metrics_compare_with_the_previous_run_of_the_same_workflow():
    first = infer("2026-12-10T06:00:00+00:00", rows=10)
    second = infer("2026-12-10T07:00:00+00:00", rows=15)
    all_runs = build([first, second])
    latest = all_runs[0]
    previous = runs.previous_run(all_runs, latest)
    assert previous["started"] < latest["started"]
    report = runs.run_report(latest, all_runs, now_ts=NOW)
    metrics = {metric["key"]: metric for metric in report["metrics"]["rows"]}
    assert metrics["rows"]["value"] == "15"
    assert metrics["rows"]["delta"] == {"text": "+5", "direction": "more"}
    assert report["metrics"]["previous"] == previous["id"]
    assert "note" not in report["metrics"]


def test_report_metrics_without_a_previous_run_have_no_delta():
    all_runs = build([infer("2026-12-10T07:00:00+00:00")])
    report = runs.run_report(all_runs[0], all_runs, now_ts=NOW)
    assert all("delta" not in metric for metric in report["metrics"]["rows"])
    assert report["metrics"]["note"] == "No earlier run of this workflow to compare with."


def test_delta_text_is_honest_per_metric_kind():
    assert runs._delta(240, 180, "duration") == {"text": "+1 min", "direction": "longer"}
    assert runs._delta(180, 240, "duration") == {"text": "-1 min", "direction": "shorter"}
    assert runs._delta(5, 5, "count") == {"text": "no change", "direction": "same"}
    assert runs._delta(0.9, 0.8, "points") == {"text": "+10.0 points", "direction": "higher"}
    assert runs._delta(0.7, 0.8, "points")["direction"] == "lower"


def test_agreement_metric_uses_the_verify_summary():
    verify = event("2026-12-10T07:01:00+00:00", action="workflow_execute",
                   target="verify_crops", result="ok",
                   summary={"agreement_rate": 0.825, "rows": []})
    all_runs = build([verify])
    metrics = {metric["key"]: metric
               for metric in runs.run_report(all_runs[0], all_runs)["metrics"]["rows"]}
    assert metrics["agreement"]["value"] == "82.5%"


# --- charts -----------------------------------------------------------------

def test_timeline_needs_two_events_and_marks_their_outcomes():
    single = build([infer("2026-12-10T07:00:00+00:00")])[0]
    assert runs.timeline_chart(single) is None   # no empty frame for one event

    paired = build([start("2026-12-10T07:00:00+00:00"),
                    stop("2026-12-10T07:10:00+00:00", result="failed")])[0]
    chart = runs.timeline_chart(paired)
    assert chart["kind"] == "timeline"
    assert chart["title"] == "Events during the run"
    assert "?" not in chart["title"]
    assert [mark["left_pct"] for mark in chart["marks"]] == [0.0, 100.0]
    assert [mark["tone"] for mark in chart["marks"]] == ["ok", "error"]
    assert chart["start_label"] == "07:00:00" and chart["end_label"] == "07:10:00"
    assert all(mark["tip"] for mark in chart["marks"])


def test_progress_chart_only_applies_to_annotation_and_needs_timestamped_rows():
    proposal = build([propose("2026-12-10T07:05:00+00:00")])[0]
    assert runs.progress_chart(proposal, []) is None
    annotation = build([start("2026-12-10T07:00:00+00:00"),
                        stop("2026-12-10T07:10:00+00:00")])[0]
    assert runs.progress_chart(annotation, [{"image": "a.jpg"}]) is None
    rows = [{"ts": "2026-12-10T07:02:00+00:00"}, {"ts": "2026-12-10T07:04:00+00:00"},
            {"ts": "2026-12-10T07:06:00+00:00"}]
    chart = runs.progress_chart(annotation, rows)
    assert chart["kind"] == "line"
    assert chart["title"] == "Frames done over time"
    assert [point["y"] for point in chart["series"][0]["points"]] == [1, 2, 3]
    # Rows outside the run window are not the run's progress.
    assert runs.progress_chart(annotation, [
        {"ts": "2026-12-10T07:30:00+00:00"}, {"ts": "2026-12-10T07:40:00+00:00"},
    ]) is None


def test_a_chart_is_never_an_empty_frame():
    # Unsupported charts are simply absent - never a titled placeholder.
    run = build([infer("2026-12-10T07:00:00+00:00")])[0]
    assert runs.charts_view(run) == []
    for chart in runs.charts_view(build([start("2026-12-10T07:00:00+00:00"),
                                        stop("2026-12-10T07:10:00+00:00")])[0]):
        assert "placeholder" not in chart and chart.get("kind")


def test_gpu_memory_chart_needs_two_samples_inside_the_run_window():
    run = build([start("2026-12-10T07:00:00+00:00"),
                 stop("2026-12-10T07:10:00+00:00")])[0]
    now = runs.parse_ts(NOW)
    assert runs.gpu_memory_chart(run, [], now) is None
    one = [{"ts": "2026-12-10T07:02:00+00:00", "gpus": [{"index": 0, "used_mib": 1024}]}]
    assert runs.gpu_memory_chart(run, one, now) is None
    samples = [
        {"ts": "2026-12-10T07:02:00+00:00", "gpus": [{"index": 0, "used_mib": 1024},
                                                    {"index": 1, "used_mib": 4096}]},
        {"ts": "2026-12-10T07:06:00+00:00", "gpus": [{"index": 0, "used_mib": 8192}]},
    ]
    chart = runs.gpu_memory_chart(run, samples, now)
    assert chart["kind"] == "line"
    assert chart["title"] == "GPU memory during the run"
    assert [point["y"] for point in chart["series"][0]["points"]] == [4096, 8192]
    assert "peak 4.0 GB" in chart["caption"] or "peak 8.0 GB" in chart["caption"]
    # A sample outside the run window is not the run's memory.
    outside = [{"ts": "2026-12-10T09:00:00+00:00", "gpus": [{"index": 0, "used_mib": 1}]},
               {"ts": "2026-12-10T10:00:00+00:00", "gpus": [{"index": 0, "used_mib": 2}]}]
    assert runs.gpu_memory_chart(run, outside, now) is None


def test_charts_list_keeps_only_supported_charts_for_the_run():
    annotation = build([start("2026-12-10T07:00:00+00:00"),
                        stop("2026-12-10T07:10:00+00:00")])[0]
    assert [chart["id"] for chart in runs.charts_view(annotation)] == ["timeline"]
    export_run = build([export("2026-12-10T07:00:00+00:00")])[0]
    assert runs.charts_view(export_run) == []


# --- log --------------------------------------------------------------------

def test_log_levels_come_from_the_recorded_result():
    annotation = build([start("2026-12-10T07:00:00+00:00"),
                        stop("2026-12-10T07:02:00+00:00", result="refused")])[0]
    log = runs.log_view(annotation)
    assert [row["level"] for row in log["rows"]] == ["Info", "Warning"]
    assert [row["tone"] for row in log["rows"]] == ["info", "warning"]
    assert [row["clock"] for row in log["rows"]] == ["07:00:00", "07:02:00"]
    assert [row["source"] for row in log["rows"]] == [
        "Started annotation", "Stopped annotation"]
    # A single-line message is one plain line, not a disclosure.
    assert all(row["multiline"] is False for row in log["rows"])
    assert all("first_line" not in row for row in log["rows"])
    failed = build([event("2026-12-10T07:01:00+00:00", action="infer",
                          status="backend_error", reason="vLLM down")])[0]
    row = runs.log_view(failed)["rows"][0]
    assert row["level"] == "Error" and row["tone"] == "error"
    assert "vLLM down" in row["detail"]
    assert row["detail"] == "Failed · vLLM down"


def test_only_a_multi_line_message_is_a_disclosure():
    traceback = ("Traceback (most recent call last):\n  File \"x.py\", line 1\n"
                 "RuntimeError: vLLM down")
    failure = event("2026-12-10T07:01:00+00:00", action="infer",
                    status="backend_error", reason="vLLM down", stderr=traceback)
    row = runs.log_view(build([failure])[0])["rows"][0]
    assert row["multiline"] is True
    assert row["first_line"] == "Failed · vLLM down"
    assert row["continuation_lines"] == 3
    assert row["detail"].startswith("Failed · vLLM down\nTraceback")
    assert "RuntimeError: vLLM down" in row["detail"]


def test_the_last_error_is_mirrored_and_its_row_opens():
    run = build([start("2026-12-10T07:00:00+00:00"),
                 stop("2026-12-10T07:04:00+00:00", result="failed")])[0]
    log = runs.log_view(run)
    assert log["failure"] == {"clock": "07:04:00",
                              "source": "Stopped annotation",
                              "message": "Failed"}
    assert log["rows"][-1]["open"] is True
    assert all(not row.get("open") for row in log["rows"][:-1])
    # No failure: no mirrored line at all (never a null).
    assert "failure" not in runs.log_view(build([infer(
        "2026-12-10T07:00:00+00:00")])[0])


def test_log_tail_is_bounded_and_downloadable():
    items = runs.run_items([infer(f"2026-12-10T07:{minute:02d}:00+00:00")
                            for minute in range(0, runs.LOG_TAIL + 5)])
    log = runs.log_view({"id": "IN-2026-12-10-0000", "events": items})
    assert len(log["rows"]) == runs.LOG_TAIL
    assert log["note"].startswith(f"Last {runs.LOG_TAIL} of")
    assert log["download"]["href"].endswith("/artifacts/log")
    assert log["download"]["filename"].endswith(".jsonl")


def test_log_detail_is_bounded():
    big = infer("2026-12-10T07:00:00+00:00")
    big["stdout"] = "\n".join("x" * 100 for _ in range(200))
    row = runs.log_view(build([big])[0])["rows"][0]
    assert row["multiline"] is True
    assert len(row["detail"]) <= runs.DETAIL_LIMIT + 100
    assert "full event in the downloaded log" in row["detail"]


# --- export -----------------------------------------------------------------

def test_export_view_hands_the_page_server_built_options():
    run = build([infer("2026-12-10T07:00:00+00:00")])[0]
    block = runs.export_view(run)
    assert block["options"] == {"source": "run", "filter_field": "run_id",
                                "filter_value": run["id"], "format": "json"}
    assert block["preview_path"] == "/api/export/preview"
    assert block["write_path"] == "/api/export"


def test_export_rows_are_the_run_events_and_unknown_ids_are_empty():
    run = build([infer("2026-12-10T07:00:00+00:00")])[0]
    rows = runs.export_rows(run["id"], events=[infer("2026-12-10T07:00:00+00:00")])
    assert len(rows) == 1
    assert rows[0]["action"] == "infer"
    assert tuple(rows[0]) == runs.EXPORT_COLUMNS
    assert runs.export_rows("IN-1970-01-01-0000", events=[]) == []


# --- composed payloads ------------------------------------------------------

def test_run_report_has_every_section_and_no_banned_strings():
    all_runs = build([start("2026-12-10T07:00:00+00:00"),
                      stop("2026-12-10T07:10:00+00:00")])
    report = runs.run_report(all_runs[0], all_runs, now_ts=NOW)
    assert set(report) == {"run", "inputs", "metrics", "charts", "artifacts",
                           "log", "export", "legend_title", "status_legend"}
    # A two-event annotation run has one real chart (the timeline) - no
    # placeholder frame is ever sent.
    assert [chart["id"] for chart in report["charts"]] == ["timeline"]
    assert all("placeholder" not in chart for chart in report["charts"])
    text = json.dumps(report)
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text, banned


def test_every_page_payload_has_no_banned_strings():
    events = [infer("2026-12-10T07:00:00+00:00", status="backend_error"),
              propose("2026-12-10T07:05:00+00:00", result="refused")]
    for filters in ({}, {"workflow": "export"}, {"range": "all"}):
        view = runs.runs_page(events, filters, now_ts=NOW)
        text = json.dumps(view)
        for banned in ("null", "not_measured", "NaN", "undefined"):
            assert banned not in text, banned
    all_runs = build(events)
    for run in all_runs:
        text = json.dumps(runs.run_report(run, all_runs, now_ts=NOW))
        for banned in ("null", "not_measured", "NaN", "undefined"):
            assert banned not in text, banned


# --- run names --------------------------------------------------------------

def test_run_name_is_the_workflow_plus_the_start_date():
    found = build([infer("2026-12-10T07:08:00+00:00")])
    assert runs.run_name(found[0]) == "Inference run · 10 Dec 2026"


def test_run_name_says_last_data_when_no_start_is_recorded():
    assert runs.run_name_for("Annotation", last="2026-11-17T18:56:21+00:00") == (
        "Annotation run · last data 17 Nov 2026")


def test_run_name_appends_a_version_only_when_recorded():
    assert runs.run_name_for(
        "Classifier comparison", started="2026-11-27T06:56:14Z") == (
            "Classifier comparison run · 27 Nov 2026")
    assert runs.run_name_for(
        "Classifier comparison", started="2026-11-27T06:56:14Z",
        version="1.1") == "Classifier comparison run · 27 Nov 2026 · v1.1"


def test_schema_version_is_never_printed_as_a_run_version():
    found = build([event("2026-12-10T07:00:00+00:00", action="infer",
                         status="ok", schema_version=2)])
    assert "v2" not in runs.run_name(found[0])
    assert runs.recorded_version(found[0]) is None


def test_recorded_version_reads_the_event_field_or_argv():
    by_field = build([event("2026-12-10T07:00:00+00:00", action="infer",
                            status="ok", version="2.3")])
    assert runs.recorded_version(by_field[0]) == "2.3"
    by_argv = build([event("2026-12-10T07:00:00+00:00", action="infer",
                           status="ok", argv=["tool", "--version", "1.1"])])
    assert runs.recorded_version(by_argv[0]) == "1.1"


def test_run_row_and_report_header_carry_the_name():
    events = [infer("2026-12-10T07:08:00+00:00")]
    found = build(events)
    row = runs.run_row(found[0], runs.parse_ts(NOW))
    assert row["name"] == "Inference run · 10 Dec 2026"
    report = runs.run_report(found[0], found, now_ts=NOW)
    assert report["run"]["name"] == row["name"]
