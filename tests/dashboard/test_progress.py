"""Unit tests for the Progress page view (dashboard/progress.py).

Every value the page renders is formatted here, so this is where "never draw a
one-point chart", "never render null / not_measured / NaN" and "no machine ID as
a title" are proven rather than promised.
"""

from dashboard import progress, state

NOW = "2026-12-10T08:00:00+00:00"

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
    assert "Updated" in line and "307 frames read" in line
    assert "20260810_054941__3184133.jpg" in line
    assert "No per-frame timestamps" in line
    for banned in ("G:/secret", "raw.jsonl", "rate basis", "mtime", "null"):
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
    assert [c["id"] for c in view["charts"]] == ["overall", "errors", "latency"]
    assert view["charts"][0]["placeholder"] == "Not enough data yet"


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

def test_latency_is_a_placeholder_without_recorded_latencies():
    chart = progress.latency_chart(annotation_rows())
    assert chart["placeholder"] == "Not enough data yet"
    assert "Latency p50 / p95" in chart["note"]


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

def test_progress_view_has_summary_provenance_and_three_live_charts():
    view = progress.build_progress_view(annotation_rows(), PROGRESS, NOW)
    assert set(view) == {"summary", "provenance", "charts"}
    assert [c["id"] for c in view["charts"]] == ["overall", "errors", "latency"]
    no_banned(view)


def test_curve_view_always_has_the_two_quality_slots_and_no_banned_strings():
    view = progress.build_curve_view({}, [])
    assert [c["id"] for c in view["charts"]] == ["false-accept", "false-reject"]
    assert all(c["placeholder"] == "Not enough data yet" for c in view["charts"])
    assert view["drilldown"]["entries"] == []
    no_banned(view)
