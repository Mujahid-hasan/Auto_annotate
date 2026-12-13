"""Unit tests for the Progress page view (dashboard/progress.py).

Every value the page renders is formatted here, so this is where "never draw a
one-point chart", "never render null / not_measured / NaN" and "no machine ID as
a title" are proven rather than promised.
"""

from datetime import datetime, timezone

from dashboard import progress, state

NOW = "2026-12-10T08:00:00+00:00"
LIVE_NOW = "2026-12-12T16:20:00+00:00"
SAMPLER_MTIME = datetime(2026, 12, 12, 8, 22, tzinfo=timezone.utc).timestamp()

PROGRESS = {
    "done": 307, "planned": 680, "tokens": 147578179,
    "tiles_ok": 15076, "tiles_expected": 30046,
    "errors": 75, "quarantine": 75,
    "latency_p50": None, "latency_p95": None,
    "tokens_per_s": None, "eta_s": None,
    "last_write": "2026-12-10T07:59:00+00:00",
    "last_frame": "images/inf/cv2/20260810_054941__3184133.jpg",
    "stalled": False, "source": "G:/secret/raw.jsonl",
    "rate_basis": "file mtime only - rate unavailable",
}


def curve_rows(arm="arm-a", column="twins-allowed", metric_scale=1.0):
    rows = []
    for index, threshold in enumerate((0.0, 0.1, 0.3, 0.6, 0.9)):
        rows.append({
            "arm": arm, "column": column, "threshold": str(threshold),
            "false_accept_rate": str(round(0.001 * index * metric_scale, 6)),
            "false_accept_wilson_lo": str(round(0.0005 * index * metric_scale, 6)),
            "false_accept_wilson_hi": str(round(0.002 * index * metric_scale, 6)),
            "false_accept_num": str(index), "false_accept_den": "201",
            "false_reject_rate": str(round(0.1 * (5 - index), 6)),
            "false_reject_wilson_lo": "0.05", "false_reject_wilson_hi": "0.2",
            "false_reject_num": str(index), "false_reject_den": "622",
            "touches_rate": str(round(0.05 * index, 6)),
            "touches_wilson_lo": "0.01", "touches_wilson_hi": "0.1",
            "touches_num": str(index), "touches_den": "823",
        })
    return rows


CURVES = {"crop-verification/telehandler": curve_rows("arm-a") + curve_rows("arm-b")}


def annotation_rows(count=4, errors=(0, 1, 0, 2), quarantine=(0, 1, 0, 2),
                    latencies=None):
    rows = []
    for index in range(count):
        row = {"image": f"f{index}.jpg", "n_slices": 4,
               "prompt_tokens": 10, "tile_status": {"ok": 4},
               "n_bad_status": errors[index] if index < len(errors) else 0,
               "bad_replies": [{}] * (quarantine[index] if index < len(quarantine) else 0)}
        if latencies and index < len(latencies) and latencies[index] is not None:
            row["latency_s"] = latencies[index]
        rows.append(row)
    return rows


def no_banned(view):
    text = repr(view)
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text, banned


# --- summary strip ----------------------------------------------------------

def test_summary_formats_known_values_and_omits_unknowns():
    items = progress.summary_items(PROGRESS)
    by_key = {item["key"]: item["value"] for item in items}
    assert by_key["Frames"] == "307 / 680"
    assert by_key["Tokens"] == "147.6M"
    assert by_key["Errors"] == "75"
    assert by_key["Quarantined"] == "75"
    assert by_key["Tiles"] == "15,076 / 30,046"
    # Null latency and ETA are absent, not printed as placeholders.
    assert "Latency p50" not in by_key and "Latency p95" not in by_key
    assert "ETA" not in by_key
    no_banned(items)


def test_summary_prints_latency_and_eta_only_when_measured():
    measured = dict(PROGRESS, latency_p50=1.25, latency_p95=2.5, eta_s=1440)
    by_key = {item["key"]: item["value"] for item in progress.summary_items(measured)}
    assert by_key["Latency p50"] == "1.25 s"
    assert by_key["Latency p95"] == "2.50 s"
    assert by_key["ETA"] == "24 min"


def test_summary_tolerates_an_empty_snapshot():
    assert progress.summary_items({}) == []
    assert progress.summary_items(None) == []


# --- provenance -------------------------------------------------------------

def test_provenance_is_plain_words_without_paths_or_internal_reasoning():
    line = progress.provenance_line(PROGRESS, NOW)
    # Freshness moved to the banner and the missing-reason clauses to the facts:
    # this line says only what was read.
    assert line == "307 frames read · Latest frame 20260810_054941__3184133.jpg"
    for banned in ("G:/secret", "raw.jsonl", "rate basis", "mtime", "null",
                   "No per-frame timestamps"):
        assert banned not in line, banned


def test_provenance_reports_throughput_when_measured():
    line = progress.provenance_line(dict(PROGRESS, tokens_per_s=123.4), NOW)
    assert "Throughput 123.4 tok/s" in line
    assert "No per-frame timestamps" not in line


def test_provenance_for_an_empty_log_teaches():
    line = progress.provenance_line({"done": 0})
    assert "No frames read yet" in line
    assert "null" not in line.lower()


# --- question 1: overall progress -------------------------------------------

def test_overall_bar_has_done_and_remaining_without_invented_in_flight():
    chart = progress.overall_chart(PROGRESS)
    assert chart["kind"] == "bar"
    assert [s["label"] for s in chart["segments"]] == ["Done", "Remaining"]
    assert chart["segments"][0]["percent"] == 45.1
    assert chart["segments"][1]["value"] == 373
    assert "307 of 680 frames done (45%)" in chart["caption"]
    # No ETA/rate in the caption when the backend did not compute them.
    assert "ETA" not in chart["caption"] and "tok/s" not in chart["caption"]
    no_banned(chart)


def test_overall_bar_shows_in_flight_when_reported_and_eta_when_known():
    chart = progress.overall_chart(dict(PROGRESS, in_flight=2, eta_s=1440,
                                        tokens_per_s=100.0))
    assert [s["label"] for s in chart["segments"]] == ["Done", "In flight", "Remaining"]
    assert "ETA 24 min" in chart["caption"]
    assert "100 tok/s" in chart["caption"]


def test_overall_bar_omits_the_chart_without_a_plan():
    assert progress.overall_chart({"done": 3})["placeholder"] == "Not enough data yet"
    view = progress.build_progress_view([], {"done": 0})
    assert [c["id"] for c in view["charts"]] == ["overall"]
    assert view["charts"][0]["placeholder"] == "Not enough data yet"
    # An empty latency frame is not a chart: one text line says the same.
    assert "Latency p50 / p95" in view["latency_note"]


# --- question 4: errors over frames ----------------------------------------

def test_error_chart_is_cumulative_and_merges_identical_series():
    chart = progress.error_chart(annotation_rows())
    assert chart["kind"] == "line"
    assert len(chart["series"]) == 1
    assert chart["series"][0]["label"] == "Errors / quarantined"
    assert [p["y"] for p in chart["series"][0]["points"]] == [0, 1, 1, 3]
    assert chart["x"]["label"] == "Frame"
    assert chart["y"]["label"] == "Count"
    assert chart["legend"][0]["label"] == "Errors / quarantined"


def test_error_chart_keeps_distinct_series_apart():
    chart = progress.error_chart(annotation_rows(errors=(0, 2, 0, 0),
                                                quarantine=(0, 0, 1, 0)))
    assert [s["label"] for s in chart["series"]] == ["Errors", "Quarantined"]
    assert [p["y"] for p in chart["series"][0]["points"]] == [0, 2, 2, 2]
    assert [p["y"] for p in chart["series"][1]["points"]] == [0, 0, 1, 1]


def test_error_chart_needs_two_frames():
    chart = progress.error_chart(annotation_rows(count=1))
    assert chart["placeholder"] == "Not enough data yet"
    assert progress.error_chart([])["placeholder"] == "Not enough data yet"


def test_row_error_and_quarantine_helpers_match_the_snapshot_totals():
    rows = annotation_rows(errors=(0, 1, 0, 2), quarantine=(0, 1, 0, 2))
    rows.append({"error": "boom"})  # an error row without a bad-status count
    snap = state.progress_snapshot(rows, planned=10, now_ts=NOW)
    assert sum(progress.row_errors(r) for r in rows) == snap["errors"]
    assert sum(progress.row_quarantine(r) for r in rows) == snap["quarantine"]


# --- question 5: latency ----------------------------------------------------

def test_latency_has_no_chart_without_recorded_latencies():
    assert progress.latency_chart(annotation_rows()) is None
    view = progress.build_progress_view(annotation_rows(), PROGRESS, NOW)
    assert "latency" not in [chart["id"] for chart in view["charts"]]
    assert "Latency p50 / p95" in view["latency_note"]


def test_latency_is_cumulative_and_merges_identical_percentiles():
    rows = annotation_rows(count=3, latencies=(1.0, None, 1.0))
    chart = progress.latency_chart(rows)
    assert [s["label"] for s in chart["series"]] == ["p50 / p95"]
    assert [p["x"] for p in chart["series"][0]["points"]] == [1, 3]
    assert chart["y"]["label"] == "Latency"


def test_latency_keeps_p50_and_p95_apart_when_they_differ():
    chart = progress.latency_chart(annotation_rows(count=3, latencies=(1.0, 2.0, 9.0)))
    assert [s["label"] for s in chart["series"]] == ["p50", "p95"]
    assert chart["series"][1]["points"][-1]["y"] >= chart["series"][0]["points"][-1]["y"]


def test_percentile_agrees_with_state_percentile():
    values = [1.0, 3.0, 2.0, 9.0, 4.0]
    for fraction in (0.0, 0.5, 0.95, 1.0):
        assert progress.percentile(values, fraction) == state._percentile(values, fraction)


# --- questions 2-3: quality charts ----------------------------------------

def test_quality_chart_has_one_series_per_arm_with_band_and_question_title():
    chart = progress.quality_chart("false-accept", 2, "false_accept", CURVES)
    assert chart["question"] == "How often are bad crops accepted?"
    assert [s["label"] for s in chart["series"]] == [
        "Arm A · Telehandler", "Arm B · Telehandler"]
    assert all(len(s["band"]) == len(s["points"]) for s in chart["series"])
    assert chart["x"]["label"] == "Score threshold"
    assert chart["y"]["label"] == "False accept rate"
    assert "Wilson 95% band" in chart["caption"]
    # No machine ID in the title.
    assert "false_accept" not in chart["question"]
    no_banned(chart)


def test_quality_chart_excludes_baseline_arms():
    curves = {"crop-verification/mixer":
              curve_rows("baseline-always-good") + curve_rows("arm-a")}
    chart = progress.quality_chart("false-accept", 2, "false_accept", curves)
    assert [s["label"] for s in chart["series"]] == ["Arm A · Mixer"]


def test_quality_chart_is_a_placeholder_without_two_points():
    one_point = [{"arm": "arm-a", "column": "twins-allowed", "threshold": "0.5",
                  "false_accept_rate": "0.1", "false_accept_wilson_lo": "0.05",
                  "false_accept_wilson_hi": "0.2"}]
    chart = progress.quality_chart("false-accept", 2, "false_accept",
                                   {"crop-verification/telehandler": one_point})
    assert chart["placeholder"] == "Not enough data yet"
    assert "twins allowed" in chart["note"].lower()


def test_decision_line_comes_from_the_dial_the_backend_names():
    points = [{"path": "arms/arm-b/twins-allowed/dial/decision_1pct/false_accept",
               "rate": 0.0}]
    assert progress.decision_lines(points) == [
        {"value": 0.01, "label": "1% false-accept limit"}]
    assert progress.decision_lines([]) == []
    assert progress.decision_lines([{"path": "arms/other"}]) == []


def test_false_accept_chart_carries_the_real_decision_line_only():
    points = [{"path": "arms/arm-b/twins-allowed/dial/decision_1pct/false_accept"}]
    view = progress.build_curve_view(CURVES, points)
    assert view["charts"][0]["refs"] == [
        {"value": 0.01, "label": "1% false-accept limit"}]
    # No false-reject limit exists in the backend data, so none is invented.
    assert view["charts"][1]["refs"] == []


# --- drill-down catalog ----------------------------------------------------

def test_drilldown_lists_every_metric_arm_and_column_with_filters():
    view = progress.build_curve_view(CURVES)
    drill = view["drilldown"]
    assert drill["cap"] == progress.DRILLDOWN_CAP == 12
    metrics = [o["value"] for o in drill["filters"]["metric"]]
    assert metrics == ["false_accept", "false_reject", "touches"]
    # Arm B's curves are identical to Arm A's, so they are drawn once and the
    # surviving caption says which arm it also stands for.
    assert [o["label"] for o in drill["filters"]["arm"]] == ["Arm A"]
    assert any("same curve as Arm B" in e["chart"]["caption"]
               for e in drill["entries"] if e["chart"].get("caption"))
    assert [o["label"] for o in drill["filters"]["column"]] == ["Twins allowed"]
    assert drill["entries"]
    assert all(e["chart"]["question"] in progress.METRIC_QUESTIONS.values()
               for e in drill["entries"])


def test_drilldown_dedupes_identical_charts():
    # Two arms whose data are identical -> only one chart survives.
    identical = {"crop-verification/x": curve_rows("arm-a") + curve_rows("arm-b")}
    entries = progress.drilldown_entries(identical)
    signatures = [progress.chart_signature(e["chart"]) for e in entries
                  if not e["chart"].get("placeholder")]
    assert len(signatures) == len(set(signatures))
    assert len(entries) == 3  # FA, FR, touches: one per metric after dedupe


def test_drilldown_puts_real_charts_before_placeholders():
    sparse = {"crop-verification/x":
              curve_rows("arm-a") + [{"arm": "arm-b", "column": "strict",
                                      "threshold": "0.5", "false_accept_rate": "0.1"}]}
    entries = progress.drilldown_entries(sparse)
    kinds = [bool(e["chart"].get("placeholder")) for e in entries]
    assert kinds == sorted(kinds)


def test_chart_signature_distinguishes_data_and_ignores_placeholders():
    a = progress.quality_chart("false-accept", 2, "false_accept", CURVES)
    b = progress.quality_chart("false-accept", 2, "false_accept", CURVES)
    assert progress.chart_signature(a) == progress.chart_signature(b)
    assert progress.chart_signature({"placeholder": "Not enough data yet"}) is None
    other = progress.quality_chart("false-accept", 2, "false_accept",
                                   {"k": curve_rows("arm-a", metric_scale=3)})
    assert progress.chart_signature(a) != progress.chart_signature(other)


# --- labels ----------------------------------------------------------------

def test_labels_are_plain_words():
    assert progress.arm_label("arm-a") == "Arm A"
    assert progress.arm_label("baseline-always-good") == "Baseline: always good"
    assert progress.arm_label(None) == "Unknown arm"
    assert progress.column_label("twins-allowed") == "Twins allowed"
    assert progress.column_label("strict") == "Strict"
    assert progress.source_label("crop-verification/telehandler") == "Telehandler"


# --- composed payloads -----------------------------------------------------

def test_progress_view_has_summary_provenance_and_one_live_chart():
    view = progress.build_progress_view(annotation_rows(), PROGRESS, NOW)
    assert set(view) == {"summary", "freshness", "provenance", "charts",
                         "latency_note"}
    assert [c["id"] for c in view["charts"]] == ["overall"]
    no_banned(view)


def test_progress_view_draws_latency_once_it_is_recorded():
    rows = annotation_rows(count=3, latencies=(1.0, 2.0, 9.0))
    view = progress.build_progress_view(rows, PROGRESS, NOW)
    assert [c["id"] for c in view["charts"]] == ["overall", "latency"]
    assert "latency_note" not in view


def test_curve_view_always_has_the_two_quality_slots_and_no_banned_strings():
    view = progress.build_curve_view({}, [])
    assert [c["id"] for c in view["charts"]] == ["false-accept", "false-reject"]
    assert all(c["placeholder"] == "Not enough data yet" for c in view["charts"])
    assert view["drilldown"]["entries"] == []
    no_banned(view)


# --- freshness banner -------------------------------------------------------

def test_freshness_is_a_stale_banner_for_old_data():
    banner = progress.freshness_view(
        {"done": 307, "last_write": "2026-11-17T18:56:21+00:00", "stalled": True},
        "2026-12-11T00:00:00+00:00")
    assert banner["state"] == "stale" and banner["badge"] == "STALE"
    assert banner["headline"] == "Annotation data is stale · last write 18 Nov 2026"
    assert banner["when"] == ("Last write 2026-11-18 00:56 UTC+6 "
                               "(2026-11-17 18:56 UTC)")
    assert "numbers below" in banner["detail"]
    assert banner["run"]["label"] == "Annotation run"
    no_banned(banner)


def test_freshness_is_live_only_inside_the_stall_threshold():
    banner = progress.freshness_view(
        {"done": 2, "last_write": "2026-12-10T23:59:00+00:00", "stalled": False},
        "2026-12-11T00:00:00+00:00")
    assert banner["state"] == "live" and banner["badge"] == "LIVE"
    assert banner["headline"] == "Annotation data is live · updated 1 min ago"
    # One second past the backend's own stall threshold is stale, not live.
    late = progress.freshness_view(
        {"done": 2, "last_write": "2026-12-10T23:49:00+00:00", "stalled": False},
        "2026-12-11T00:00:00+00:00", stall_seconds=600)
    assert late["state"] == "stale"


def test_freshness_is_unknown_without_a_timestamp():
    banner = progress.freshness_view({"done": 0})
    assert banner["state"] == "unknown" and banner["badge"] == "NO TIMESTAMP"
    assert banner["headline"] == "Annotation data has no recorded timestamp"
    assert "cannot be called live" in banner["detail"]


# --- hardware facts ---------------------------------------------------------

HARDWARE = [
    {"ts": "2026-12-10T08:00:00+00:00", "host": "bigbeast",
     "gpus": [{"index": 0, "used_mib": 1, "total_mib": 24564,
               "util_pct": 0, "temp_c": 38},
              {"index": 1, "used_mib": 22446, "total_mib": 24564,
               "util_pct": 100, "temp_c": 70}]},
    {"ts": "2026-12-10T09:00:00+00:00", "host": "bigbeast", "gpus": [],
     "error": "probe failed"},
]


def test_hardware_summary_uses_the_last_sample_with_gpus_and_says_so():
    summary = progress.hardware_summary(HARDWARE, "2026-12-11T00:00:00+00:00")
    assert summary["state"] == "measured"
    assert summary["gpu_host"] == "bigbeast"
    assert summary["gpu_count"] == 2 and summary["in_use"] == 1
    assert summary["gpu_age"] == "16 h ago"
    assert summary["sample_age"] == "15 h ago"
    assert summary["vram_text"] == "21.9 GiB of 48.0 GiB used"
    assert "recorded no GPU rows" in summary["note"]


def test_hardware_summary_is_unavailable_without_gpu_rows():
    only_failure = [{"ts": "2026-12-10T09:00:00+00:00", "host": "bigbeast",
                     "gpus": [], "error": "probe failed"}]
    summary = progress.hardware_summary(only_failure, "2026-12-11T00:00:00+00:00")
    assert summary["state"] == "unavailable"
    assert "gpu_count" not in summary
    assert progress.hardware_summary([]) is None


def test_hardware_summary_reads_ram_when_a_sample_carries_it():
    samples = [{"ts": "2026-12-10T08:00:00+00:00", "host": "bigbeast",
                "gpus": [], "ram_used_mb": 8192, "ram_total_mb": 16384}]
    summary = progress.hardware_summary(samples, "2026-12-11T00:00:00+00:00")
    assert summary["ram_text"] == "8.0 GB of 16.0 GB used"


def test_mib_text_never_prints_zero_gib_for_a_real_mib():
    assert progress._mib_text(2) == "2 MiB"
    assert progress._mib_text(2048) == "2.0 GiB"
    assert progress._mib_text(None) is None


# --- operational facts ------------------------------------------------------

REQUESTED_FACTS = ["Elapsed runtime", "Estimated finish", "Throughput", "Epoch",
                   "Last update"]
HARDWARE_FACTS = ["GPUs in use", "VRAM used", "RAM used"]


def test_annotation_facts_cover_every_requested_fact_with_a_reason():
    facts = progress.annotation_facts(PROGRESS, {"state": "unavailable"})
    assert [fact["key"] for fact in facts] == REQUESTED_FACTS
    by_key = {fact["key"]: fact for fact in facts}
    for key in ("Elapsed runtime", "Estimated finish", "Throughput"):
        assert by_key[key].get("reason") and "value" not in by_key[key], key
    assert "not epoch-based" in by_key["Epoch"]["reason"]
    no_banned(facts)


def test_annotation_facts_add_hardware_only_while_live():
    live = progress.annotation_facts(PROGRESS, {"state": "unavailable"}, live=True)
    assert [fact["key"] for fact in live] == REQUESTED_FACTS + HARDWARE_FACTS
    by_key = {fact["key"]: fact for fact in live}
    assert by_key["GPUs in use"]["reason"] == "No stored hardware sample recorded GPU rows."
    # A finished / stalled attempt keeps its outcome facts and drops the
    # hardware rows entirely (they are not printed as "not recorded").
    finished = progress.annotation_facts(PROGRESS, {"state": "measured"})
    assert not [fact for fact in finished if fact["key"] in HARDWARE_FACTS]


def test_annotation_facts_print_values_when_measured():
    measured = dict(PROGRESS, eta_s=1440, tokens_per_s=100.0, elapsed_s=3725)
    by_key = {fact["key"]: fact for fact in progress.annotation_facts(measured)}
    assert by_key["Elapsed runtime"]["value"] == "1 h 02 min"
    assert by_key["Estimated finish"]["value"] == "in 24 min"
    assert by_key["Throughput"]["value"] == "100 tok/s"


def test_classifier_facts_use_epochs_seeds_and_real_times():
    data = {"started_at": "2026-11-27T06:56:14.591403Z",
            "updated_at": "2026-11-27T07:02:17.765770Z",
            "current_epoch": 8, "epochs_total": 8,
            "seeds_completed": 3, "seeds_total": 3,
            "current_metrics": {"peak_VRAM_alloc_MiB": 880.4},
            "cuda_cudnn_versions": {"device_index": 0, "gpu": "NVIDIA RTX A5000"}}
    by_key = {fact["key"]: fact for fact in progress.classifier_facts(data)}
    assert by_key["Elapsed runtime"]["value"] == "6 min 03 s"
    assert by_key["Epoch"]["value"] == "8 of 8"
    assert by_key["Throughput"]["value"] == "3 seeds in 6 min 03 s (about 30 seeds/h)"
    # Every recorded counter is already at its maximum, so there is no remaining
    # work to time - the reason is named instead of an invented ETA.
    assert by_key["Estimated finish"]["reason"] == (
        "No ETA - the recorded counters show no remaining work to time.")
    # A finished run shows outcome facts only: GPU / VRAM / RAM are absent.
    assert not [key for key in by_key if key in HARDWARE_FACTS]
    live = {fact["key"]: fact for fact in progress.classifier_facts(data, live=True)}
    assert live["VRAM used"]["value"] == "880 MiB peak allocated (current model)"
    assert "NVIDIA RTX A5000" in live["GPUs in use"]["reason"]
    assert live["RAM used"]["reason"] == "The progress file records no RAM sample."


# --- run selector -----------------------------------------------------------

def _entries():
    return [
        {"id": "a", "name": "A", "active": True,
         "window": {"start": "2026-12-10T07:00:00+00:00",
                    "end": "2026-12-10T09:00:00+00:00"}},
        {"id": "b", "name": "B", "active": True,
         "window": {"start": "2026-12-10T08:00:00+00:00",
                    "end": "2026-12-10T10:00:00+00:00"}},
        {"id": "c", "name": "C", "active": False,
         "window": {"start": "2026-12-09T07:00:00+00:00",
                    "end": "2026-12-09T09:00:00+00:00"}},
    ]


def test_select_run_marks_exactly_one_and_falls_back_to_the_first():
    selected = progress.select_run(_entries(), "b")
    assert [entry["id"] for entry in selected if entry["selected"]] == ["b"]
    unknown = progress.select_run(_entries(), "nope")
    assert [entry["id"] for entry in unknown if entry["selected"]] == ["a"]
    assert progress.select_run([], "x") == []


def test_concurrency_summary_counts_active_runs_and_real_overlaps():
    summary = progress.concurrency_summary(_entries())
    assert summary["text"] == "3 runs · 2 running · 0 hidden"
    assert summary["active_count"] == 2
    assert summary["overlap_count"] == 1
    assert "one annotation job at a time" in summary["note"]
    single = progress.concurrency_summary([_entries()[2]], hidden=4)
    assert single["text"] == "1 run · 0 running · 4 hidden"
    assert single["overlap_count"] == 0


def test_runs_view_lists_the_annotation_and_classifier_runs():
    old = dict(PROGRESS, last_write="2026-11-17T18:56:21+00:00", stalled=True)
    view = progress.build_runs_view(
        old,
        classifier_runs=[{"class": "excavator", "status": "complete",
                          "started_at": "2026-11-27T06:56:14Z",
                          "updated_at": "2026-11-27T07:02:17Z",
                          "current_epoch": 8, "epochs_total": 8}],
        hardware_samples=HARDWARE, now_ts=NOW)
    ids = [entry["id"] for entry in view["entries"]]
    assert ids == ["annotation", "classifier:excavator"]
    assert [entry["selected"] for entry in view["entries"]] == [True, False]
    assert view["title"] == "All runs"
    assert view["entries"][0]["name"] == "Annotation run · last data 18 Nov 2026"
    assert view["entries"][1]["name"] == (
        "Classifier comparison run · excavator · 27 Nov 2026")
    assert view["summary"]["text"] == "2 runs · 0 running · 0 hidden"
    no_banned(view)


def test_runs_view_selection_is_url_addressable_and_never_duplicates():
    old = dict(PROGRESS, last_write="2026-11-17T18:56:21+00:00", stalled=True)
    view = progress.build_runs_view(
        old,
        classifier_runs=[{"class": "excavator", "status": "running",
                          "started_at": "2026-11-27T06:56:14Z",
                          "updated_at": "2026-11-27T07:02:17Z"}],
        now_ts=NOW, requested="classifier:excavator")
    assert [entry["id"] for entry in view["entries"] if entry["selected"]] == [
        "classifier:excavator"]
    # A 13-day-old file that still says "running" is stalled, never active:
    # status words do not outvote the recorded time.
    assert view["entries"][1]["status"]["word"] == "Stalled"
    assert view["summary"]["active_count"] == 0
    fresh = progress.build_runs_view(
        old,
        classifier_runs=[{"class": "excavator", "status": "running",
                          "started_at": "2026-12-10T07:00:00Z",
                          "updated_at": "2026-12-10T07:59:00Z",
                          "current_epoch": 2, "epochs_total": 8,
                          "seeds_completed": 1, "seeds_total": 3}],
        now_ts=NOW)
    assert fresh["summary"]["active_count"] == 1
    assert fresh["now"]["state"] == "active"
    assert fresh["now"]["cards"][0]["bar"]["percent"] == 42


def test_runs_view_empty_state_teaches():
    view = progress.build_runs_view({}, now_ts=NOW)
    assert view["entries"] == []
    assert view["empty"]["title"] == "No run is recorded yet"
    assert view["summary"]["text"] == "0 runs · 0 running · 0 hidden"

# --- live progress: state, bar, ETA, throughput, hero ------------------------

LIVE_PROGRESS = {
    "class": "excavator", "status": "running",
    "started_at": "2026-12-12T06:00:00Z",
    "updated_at": "2026-12-12T16:10:00Z",
    "current_epoch": 4, "epochs_total": 8,
    "seeds_completed": 1, "seeds_total": 3,
    "current_model": "siglip2_b16", "current_seed": 7, "stage": "train",
}


def run_attempt(**overrides):
    attempt = {
        "directory": "G:/runs/excavator/runs/r10", "root": "G:/runs",
        "class": "excavator", "run_id": "r10", "mtime": SAMPLER_MTIME,
        "progress": None, "hardware": [],
        "sampler": {"remote_pid": 10, "transport_pid": 11},
        "release": None, "files": {}, "sources": [],
    }
    attempt.update(overrides)
    return attempt


def test_classifier_steps_are_epoch_steps_from_recorded_counters():
    assert progress.classifier_steps(LIVE_PROGRESS) == (12, 24)
    # A complete run is exactly total/total even when the last counters lag.
    assert progress.classifier_steps(dict(LIVE_PROGRESS, status="complete",
                                          current_epoch=7)) == (24, 24)
    # An overshooting counter is capped, never above 100%.
    assert progress.classifier_steps(dict(LIVE_PROGRESS, current_epoch=99)) == (24, 24)
    # Seeds alone are still a real fraction.
    assert progress.classifier_steps({"seeds_completed": 1, "seeds_total": 3}) == (1, 3)
    assert progress.classifier_steps({}) == (None, None)


def test_progress_bar_needs_a_real_pair_and_indeterminate_carries_no_percent():
    bar = progress.progress_bar(1, 4, "1 of 4 steps")
    assert bar["percent"] == 25 and bar["indeterminate"] is False
    assert bar["text"] == "1 of 4 steps"
    assert progress.progress_bar(None, 4) is None
    assert progress.progress_bar(1, 0) is None
    unknown = progress.indeterminate_bar("Progress not published yet")
    assert unknown["indeterminate"] is True and "percent" not in unknown


def test_classifier_eta_prefers_a_recorded_number_then_the_measured_rate():
    assert progress.classifier_eta(
        dict(LIVE_PROGRESS, eta_s=300), LIVE_NOW) == {"seconds": 300}
    # 12 of 24 steps in 10 h 10 min -> the same span remains.
    assert progress.classifier_eta(LIVE_PROGRESS, LIVE_NOW) == {
        "seconds": 36600.0, "estimated": True}
    stale = dict(LIVE_PROGRESS, updated_at="2026-12-11T16:10:00Z")
    assert "stale" in progress.classifier_eta(stale, LIVE_NOW)["reason"]
    assert progress.classifier_eta(
        dict(LIVE_PROGRESS, status="complete"), LIVE_NOW)["reason"] == "the run is finished"
    assert progress.classifier_eta({}, LIVE_NOW)["reason"] == (
        "no recorded work counters yet")


def test_classifier_elapsed_measures_an_active_run_to_now_and_a_finished_span():
    assert progress.classifier_elapsed(LIVE_PROGRESS, True, LIVE_NOW) == (
        37200.0, "since start")
    # The sampler time is a recorded fallback, and is named as such.
    assert progress.classifier_elapsed(
        {}, True, LIVE_NOW,
        started_fallback="2026-12-12T08:22:00Z") == (28680.0, "since the sampler started")
    finished = dict(LIVE_PROGRESS, status="complete")
    assert progress.classifier_elapsed(finished, False, LIVE_NOW) == (36600.0, "recorded span")
    assert progress.classifier_elapsed({}, False)[0] is None


def test_classifier_throughput_uses_recorded_images_then_seeds_then_steps():
    recorded = dict(LIVE_PROGRESS,
                    current_metrics={"throughput_img_s": 294.01})
    assert progress.classifier_throughput(recorded, 100) == "294 img/s (recorded)"
    assert progress.classifier_throughput(
        {"seeds_completed": 3}, 363) == "3 seeds in 6 min 03 s (about 30 seeds/h)"
    assert progress.classifier_throughput(
        {"seeds_total": 3, "current_epoch": 2, "epochs_total": 4}, 3600) == (
            "about 2 epoch steps/h (1 h)")
    assert progress.classifier_throughput({}, None) is None


def test_attempt_state_in_flight_is_running_before_progress_is_published():
    state_now = progress.attempt_state(run_attempt(), LIVE_NOW)
    assert state_now["word"] == "Running" and state_now["active"] is True
    assert state_now["data_state"] == "unpublished"
    assert state_now["age_text"] == "8 h ago"
    assert "publishes progress" in state_now["detail"]
    fresh = progress.attempt_state(
        run_attempt(progress=LIVE_PROGRESS), LIVE_NOW)
    assert fresh["data_state"] == "live" and fresh["active"] is True


def test_attempt_state_never_calls_a_stale_running_file_active():
    stale = dict(LIVE_PROGRESS, updated_at="2026-12-11T16:10:00Z")
    stalled = progress.attempt_state(
        run_attempt(sampler=None, progress=stale), LIVE_NOW)
    assert stalled["word"] == "Stalled" and stalled["active"] is False
    assert stalled["data_state"] == "stale"
    running = progress.attempt_state(
        run_attempt(sampler=None, progress=LIVE_PROGRESS), LIVE_NOW)
    assert running["word"] == "Running" and running["active"] is True
    assert progress.attempt_state(
        run_attempt(sampler=None, progress=dict(LIVE_PROGRESS, status="complete")),
        LIVE_NOW)["word"] == "Complete"
    assert progress.attempt_state(
        run_attempt(sampler=None, progress=dict(LIVE_PROGRESS, status="failed")),
        LIVE_NOW)["word"] == "Failed"
    assert progress.attempt_state(
        run_attempt(sampler=None, release={"released": True}), LIVE_NOW)["word"] == "Released"
    assert progress.attempt_state(run_attempt(sampler=None), LIVE_NOW)["word"] == "Unknown"


def test_attempt_state_treats_a_half_written_file_as_unknown_not_failed():
    half = {"status": "failed", "malformed": True,
            "errors": ["malformed or still being written"]}
    state_now = progress.attempt_state(
        run_attempt(sampler=None, progress=half), LIVE_NOW)
    assert state_now["word"] == "Unknown" and state_now["active"] is False
    assert "malformed or still being written" in state_now["detail"]
    # An in-flight attempt keeps its running state; only progress is unknown.
    in_flight = progress.attempt_state(run_attempt(progress=half), LIVE_NOW)
    assert in_flight["word"] == "Running" and in_flight["data_state"] == "unpublished"


def test_classifier_entry_keeps_two_runs_of_one_class_apart():
    first = progress.classifier_run_entry(
        run_attempt(run_id="r1", progress=dict(LIVE_PROGRESS, run_id="r1")), LIVE_NOW)
    second = progress.classifier_run_entry(
        run_attempt(run_id="r2", progress=dict(LIVE_PROGRESS, run_id="r2")), LIVE_NOW)
    assert first["id"] != second["id"]
    assert first["bar"] == second["bar"]  # same counters, honestly the same bar
    assert first["id"] == "classifier:excavator:r1"


def test_classifier_entry_says_not_recorded_instead_of_a_percentage():
    entry = progress.classifier_run_entry(run_attempt(), LIVE_NOW)
    assert entry["bar"]["indeterminate"] is True
    assert entry["done_text"] == "Progress not published yet"
    assert entry["model_text"] == "Model not recorded yet"
    assert entry["elapsed_text"].startswith("Elapsed ")
    assert entry["eta_text"].startswith("ETA not computable")
    assert entry["task_text"] == "Excavator crop classifier comparison"
    assert entry["age_text"] == "8 h ago"
    for fact in entry["facts"]:
        assert fact.get("value") or fact.get("reason"), fact
        assert "null" not in repr(fact).lower()
    no_banned(entry)


def test_classifier_entry_reads_gpu_vram_and_ram_from_its_own_hardware():
    hardware = [
        {"ts": "2026-12-12T16:00:00+00:00", "host": "run host",
         "gpus": [{"index": 0, "used_mib": 900, "total_mib": 20475, "util_pct": 40},
                  {"index": 1, "used_mib": 4, "total_mib": 20475, "util_pct": 0}],
         "ram_used_mb": 8192, "ram_total_mb": 65536},
    ]
    entry = progress.classifier_run_entry(
        run_attempt(progress=LIVE_PROGRESS, hardware=hardware), LIVE_NOW)
    by_key = {fact["key"]: fact for fact in entry["facts"]}
    assert "1 of 2 cards in use" in by_key["GPUs in use"]["value"]
    assert "GiB used" in by_key["VRAM used"]["value"]
    assert by_key["RAM used"]["value"] == "8.0 GB of 64.0 GB used"
    assert entry["bar"]["percent"] == 50


def test_live_now_lists_every_active_run_and_never_dresses_history_as_live():
    active = progress.live_now([
        {"id": "a", "active": True, "status": {"word": "Running", "tone": "live"},
         "task_text": "A", "data_ts": "2026-12-12T16:00:00Z"},
        {"id": "b", "active": True, "status": {"word": "Running", "tone": "live"},
         "task_text": "B", "data_ts": "2026-12-12T16:01:00Z"},
    ])
    assert active["state"] == "active" and active["title"] == "Running now"
    assert active["active"] == 2
    assert [card["entry_id"] for card in active["cards"]] == ["a", "b"]
    assert "headline" not in active
    # A finished run is not "running now": the block says nothing is running
    # and All runs still lists the history.
    last = progress.live_now([
        {"id": "old", "active": False, "status": {"word": "Complete", "tone": "ok"},
         "task_text": "Old", "data_ts": "2026-12-01T00:00:00Z"},
        {"id": "new", "active": False, "status": {"word": "Stalled", "tone": "warning"},
         "task_text": "New", "data_ts": "2026-12-12T00:00:00Z"},
    ])
    assert last["state"] == "empty" and last["cards"] == []
    assert last["headline"] == "Nothing is running."
    empty = progress.live_now([])
    assert empty["state"] == "empty" and empty["cards"] == []


def test_runs_view_marks_the_active_run_first_and_counts_it():
    view = progress.build_runs_view(
        dict(PROGRESS, last_write="2026-11-17T18:56:21+00:00", stalled=True),
        classifier_runs=[run_attempt(progress=LIVE_PROGRESS)], now_ts=LIVE_NOW)
    assert view["entries"][0]["id"] == "classifier:excavator:r10"
    assert view["entries"][0]["active"] is True
    assert view["entries"][1]["id"] == "annotation"
    assert view["summary"]["active_count"] == 1
    assert view["now"]["state"] == "active"
    no_banned(view)

def test_attempts_reusing_a_run_id_stay_apart():
    # The harness reused one run_id across r7 and r8; the archive directory
    # name is the readable identity, so the two entries never collide.
    first = progress.classifier_run_entry(run_attempt(
        run_id="same", sources=["G:/runs/excavator/runs/attempt-a"],
        progress=dict(LIVE_PROGRESS, run_id="same", source_sha256="a" * 64)), LIVE_NOW)
    second = progress.classifier_run_entry(run_attempt(
        run_id="same", sources=["G:/runs/excavator/runs/attempt-b"],
        progress=dict(LIVE_PROGRESS, run_id="same", source_sha256="b" * 64)), LIVE_NOW)
    assert first["id"] != second["id"]
    assert first["id"].endswith("attempt-a")
    assert second["id"].endswith("attempt-b")


# --- grouped runs: one dropdown per experiment ------------------------------

def group_entry(label, data_ts, word="Complete", active=False, family=None, **extra):
    entry = {
        "id": f"classifier:excavator:{label}",
        "name": f"Classifier comparison run · excavator · {label}",
        "source": "Classifier progress file",
        "family": family or {"id": "classifier:excavator",
                             "kind": "Classifier comparison",
                             "subject": "Excavator"},
        "attempt_label": label,
        "status": {"word": word, "tone": "ok"},
        "active": active,
        "data_ts": data_ts,
        "age_text": "1 h ago",
        "started_text": "Started 13 Dec 2026 00:26 UTC+6",
        "duration_text": "Took 58 s",
    }
    entry.update(extra)
    return entry


def test_groups_nest_attempts_newest_first_in_one_family():
    groups = progress.build_run_groups([
        group_entry("excavator-20261212-gate-v1-muja-g2-r10", "2026-12-12T18:09:35Z",
                    word="Released"),
        group_entry("excavator-20261212-gate-v1-muja-g2-r11", "2026-12-12T18:26:25Z",
                    word="Running", active=True),
        group_entry("excavator-20261211-gate-v1-muja-g2-r9", "2026-12-11T08:13:48Z"),
    ])
    assert len(groups) == 1
    group = groups[0]
    assert [row["short"] for row in group["attempts"]] == ["r11", "r10", "r9"]
    assert group["active"] is True and group["open"] is True
    assert group["title"].startswith("Classifier comparison · Excavator · 13 Dec")
    assert group["summary_text"] == "1 running now · 3 attempts"


def test_groups_keep_families_apart_and_list_the_newest_family_first():
    annotation = {"id": "annotation", "name": "Annotation run",
                  "family": {"id": "annotation:telehandler", "kind": "Annotation",
                             "subject": "Telehandler"},
                  "attempt_label": "annotation log",
                  "status": {"word": "Stalled", "tone": "warning"},
                  "active": False, "data_ts": "2026-11-17T18:56:21Z",
                  "started_text": "Start not recorded",
                  "duration_text": "Duration not recorded"}
    groups = progress.build_run_groups([
        annotation,
        group_entry("excavator-20261212-gate-v1-muja-g2-r11",
                    "2026-12-12T18:26:25Z"),
    ])
    assert [group["id"] for group in groups] == ["classifier:excavator",
                                                 "annotation:telehandler"]
    assert groups[1]["title"] == "Annotation · Telehandler · 18 Nov 2026"


def test_groups_never_invent_attempts():
    assert progress.build_run_groups([]) == []
    groups = progress.build_run_groups([group_entry("run-r1", "2026-12-12T18:26:25Z")])
    assert len(groups) == 1 and len(groups[0]["attempts"]) == 1


def test_attempt_short_label_reads_the_attempt_id():
    assert progress.attempt_short_label("excavator-20261212-gate-v1-muja-g2-r11") == "r11"
    assert progress.attempt_short_label("excavator-20261211-gate-v1-muja-g1") == "gate-v1-muja-g1"
    assert progress.attempt_short_label("54b105cd-14f245") == "54b105cd-14f245"
    assert progress.attempt_short_label(None) == "attempt"
    # A colliding rN is widened to its batch name.
    assert progress.attempt_short_label(
        "excavator-20261211-gate-v1-muja-g1-r2", unique=True) == "gate-v1-muja-g1-r2"


def test_group_rows_disambiguate_repeated_r_numbers():
    groups = progress.build_run_groups([
        group_entry("excavator-20261212-gate-v1-muja-g2-r2", "2026-12-12T06:00:00Z"),
        group_entry("excavator-20261211-gate-v1-muja-g1-r2", "2026-12-11T06:00:00Z"),
    ])
    assert [row["short"] for row in groups[0]["attempts"]] == [
        "gate-v1-muja-g2-r2", "gate-v1-muja-g1-r2"]
    assert groups[0]["summary_text"] == "no attempt running · 2 attempts"


def test_group_summary_count_is_singular_for_one_attempt():
    groups = progress.build_run_groups([group_entry("run-r1", "2026-12-12T06:00:00Z")])
    assert groups[0]["summary_text"] == "no attempt running · 1 attempt"


def test_duration_text_names_running_took_elapsed_or_absence():
    assert progress.duration_text(3725, active=True) == "Running 1 h 02 min"
    assert progress.duration_text(58, finished=True) == "Took 58 s"
    assert progress.duration_text(3725) == "Elapsed 1 h 02 min"
    assert progress.duration_text(None) == "Duration not recorded"


def test_started_text_names_the_sampler_only_when_it_is_the_fallback():
    moment = datetime(2026, 12, 12, 18, 26, tzinfo=timezone.utc)
    assert progress.started_text(moment) == "Started 13 Dec 2026 00:26 UTC+6"
    assert progress.started_text(moment, "sampler") == (
        "Started 13 Dec 2026 00:26 UTC+6 · from the sampler")
    assert progress.started_text(None) == "Start not recorded"


def test_attempt_row_keeps_the_bar_only_for_the_active_attempt():
    active = progress.attempt_row(group_entry(
        "run-r1", "2026-12-12T18:26:25Z", active=True, bar={"percent": 50}))
    ended = progress.attempt_row(group_entry(
        "run-r2", "2026-12-12T17:26:25Z", bar={"percent": 100}))
    assert active["bar"] == {"percent": 50}
    assert "bar" not in ended


def test_attempt_state_unverified_release_is_not_called_stopped():
    state_now = progress.attempt_state(
        run_attempt(sampler=None, release={"verified": False,
                                           "sampler_stopped": False}))
    assert state_now["word"] == "Unverified"
    assert state_now["short"] == "no verified release proof"
    assert state_now["active"] is False


def test_attempt_state_released_names_the_recorded_exit_reason():
    state_now = progress.attempt_state(
        run_attempt(sampler=None, release={"exit_reason": "failed"}))
    assert state_now["word"] == "Released"
    assert state_now["short"] == "ended without a progress file (exit reason failed)"


def test_attempt_state_keeps_released_when_the_sampler_stopped():
    # verified: false alone is a GPU-release check, not an ambiguous run state.
    state_now = progress.attempt_state(run_attempt(
        sampler=None,
        release={"sampler_stopped": True, "verified": False,
                 "exit_reason": "failed"}))
    assert state_now["word"] == "Released"


def test_annotation_entry_carries_the_errors_chart_as_its_detail():
    entry = progress.annotation_run_entry(PROGRESS, now_ts=NOW,
                                           rows=annotation_rows())
    assert [chart["id"] for chart in entry["charts"]] == ["errors"]
    sparse = progress.annotation_run_entry(PROGRESS, now_ts=NOW,
                                            rows=annotation_rows(count=1))
    assert "charts" not in sparse
    # The KPI row already prints these numbers; the entry does not repeat them.
    assert "metrics" not in entry


def test_annotation_entry_names_the_dataset_it_reads():
    row = dict(PROGRESS, source="G:/repo/reports/annotation/telehandler/raw_propose_full.jsonl")
    entry = progress.annotation_run_entry(row, now_ts=NOW)
    assert entry["family"] == {"id": "annotation:telehandler", "kind": "Annotation",
                               "subject": "Telehandler"}


def test_reference_curves_state_their_runs_and_age_never_live():
    recorded = {"crop-verification/telehandler": "2026-11-08T16:45:14+00:00",
                "crop-verification/mixer": "2026-11-11T14:32:47+00:00"}
    view = progress.build_curve_view(CURVES, [], now_ts=NOW, recorded=recorded)
    reference = view["reference"]
    assert reference["stale"] is True
    assert reference["badge"] == "REFERENCE"
    assert "Telehandler recorded 8 Nov 2026 (32 d ago)" in reference["text"]
    assert "Mixer recorded 11 Nov 2026 (29 d ago)" in reference["text"]
    assert "not live progress" in reference["text"]
    for chart in view["charts"]:
        assert chart["reference"]["stale"] is True
        assert "not live progress" in chart["reference"]["text"]
    # Without recorded times nothing is claimed about age.
    assert "reference" not in progress.build_curve_view(CURVES, [])


# --- complete metrics for every run that publishes counters -----------------

def test_dates_are_printed_in_the_owners_local_zone():
    # 12 Dec 18:26 UTC is already 13 Dec for a UTC+6 clock.
    moment = datetime(2026, 12, 12, 18, 26, tzinfo=timezone.utc)
    assert progress.run_datetime_text(moment) == "13 Dec 2026 00:26 UTC+6"
    assert progress.run_date_text(moment) == "13 Dec 2026"
    assert progress.local_label("2026-11-17T18:56:21+00:00") == "2026-11-18 00:56 UTC+6"
    assert progress.local_zone_label() == "UTC+6"
    # No moment, no invented date.
    assert progress.local_moment(None) is None


def test_time_per_epoch_averages_elapsed_over_done_steps():
    data = {"current_epoch": 4, "epochs_total": 8,
            "seeds_completed": 1, "seeds_total": 3}
    assert progress.classifier_time_per_step(data, 1200) == 100.0
    assert progress.classifier_time_per_step(data, None) is None
    assert progress.classifier_time_per_step({}, 1200) is None


def test_classifier_facts_add_time_per_epoch_and_last_update():
    data = {"started_at": "2026-11-27T06:56:14Z",
            "updated_at": "2026-11-27T07:02:17Z",
            "current_epoch": 8, "epochs_total": 8,
            "seeds_completed": 3, "seeds_total": 3}
    by_key = {fact["key"]: fact for fact in progress.classifier_facts(
        data, "2026-11-27T08:00:00Z")}
    assert by_key["Time per epoch"]["value"] == "about 15 s per epoch step"
    assert by_key["Last update"]["value"] == "58 min ago"


def test_estimated_finish_is_labelled_an_estimate_from_the_average_rate():
    data = dict(LIVE_PROGRESS, started_at="2026-12-12T06:00:00Z",
                updated_at="2026-12-12T16:10:00Z")
    by_key = {fact["key"]: fact for fact in progress.classifier_facts(
        data, LIVE_NOW)}
    assert by_key["Estimated finish"]["value"] == (
        "in 10 h 10 min (estimate from the average rate)")
    # A recorded ETA is not called an estimate.
    recorded = dict(data, eta_s=300)
    by_key = {fact["key"]: fact for fact in progress.classifier_facts(
        recorded, LIVE_NOW)}
    assert by_key["Estimated finish"]["value"] == "in 5 min"


def test_entry_counters_text_summarises_epochs_and_seeds():
    entry = progress.classifier_run_entry(
        run_attempt(progress=dict(LIVE_PROGRESS, current_epoch=4, epochs_total=8,
                                  seeds_completed=1, seeds_total=3)), LIVE_NOW)
    assert entry["counters_text"] == "4 of 8 epochs · 1 of 3 seeds"
    row = progress.attempt_row(entry)
    assert row["counters_text"] == entry["counters_text"]
    # A run with no published counters says nothing rather than zero.
    bare = progress.classifier_run_entry(run_attempt(), LIVE_NOW)
    assert bare.get("counters_text") is None
