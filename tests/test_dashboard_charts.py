from dashboard.charts import sparkline, progress_segments, wilson_band, small_multiples, dial_curves, chart_payload


def test_sparkline_viewbox_and_points():
    spec = sparkline([1, 3, 2, 5])
    assert spec["viewBox"] == "0 0 200 60"
    assert len(spec["points"]) == 4
    assert all(0 <= y <= 60 for _, y in spec["points"])


def test_progress_segments():
    segs = progress_segments(done=3, planned=10, in_flight=2)
    assert segs == [{"kind": "done", "value": 3.0},
                    {"kind": "in_flight", "value": 2.0},
                    {"kind": "remaining", "value": 5.0}]


def test_wilson_band():
    poly = wilson_band([(0.1, 0.3), (0.2, 0.4)], height=60)
    assert len(poly) == 4
    assert "polygon" in poly[0]


def test_wilson_band_uses_threshold_x_when_supplied():
    # Regression: index-based x spacing misaligns the band with a curve whose
    # thresholds are unevenly spaced (e.g. 0, 0.1, 0.3, 0.6, 1.01 in curve.csv).
    thresholds = [0.0, 0.1, 0.3, 0.6, 1.01]
    intervals = [(0.01, 0.02)] * len(thresholds)
    poly = wilson_band(intervals, thresholds=thresholds)
    lo, hi = min(thresholds), max(thresholds)
    expected = [round((t - lo) / (hi - lo) * 200, 2) for t in thresholds]
    assert [x for x, _ in poly[1]] == expected
    assert [x for x, _ in poly[2]] == list(reversed(expected))


def test_dial_band_aligns_with_rate_line_and_exposes_intervals():
    rows = []
    for threshold in (0.0, 0.1, 0.3, 0.6, 1.01):
        rows.append({
            "arm": "arm-a", "column": "twins-allowed", "threshold": str(threshold),
            "false_accept_rate": "0.02", "false_accept_wilson_lo": "0.01",
            "false_accept_wilson_hi": "0.03",
        })
    curve = dial_curves(rows)[0]
    thresholds = [p["threshold"] for p in curve["points"]]
    lo, hi = min(thresholds), max(thresholds)
    expected = [round((t - lo) / (hi - lo) * 200, 2) for t in thresholds]
    assert [x for x, _ in curve["band"][1]] == expected
    assert curve["intervals"] == [{"lo": 0.01, "hi": 0.03}] * len(rows)


def test_small_multiples_max_three_per_row():
    tiles = small_multiples([("arm-a", [1, 2]), ("arm-b", [2, 3]),
                             ("arm-c", [3, 4]), ("arm-d", [4, 5])])
    assert len(tiles) == 4
    assert tiles[0]["row"] == 0 and tiles[3]["row"] == 1


ROWS = [
    {"arm": "arm-b", "column": "twins-allowed", "threshold": "0.9",
     "false_accept_rate": "0.0", "false_accept_wilson_lo": "0.0",
     "false_accept_wilson_hi": "0.018754",
     "false_reject_rate": "0.1", "false_reject_wilson_lo": "0.08",
     "false_reject_wilson_hi": "0.12",
     "touches_rate": "0.4", "touches_wilson_lo": "0.35",
     "touches_wilson_hi": "0.45"},
    {"arm": "arm-b", "column": "twins-allowed", "threshold": "0.6",
     "false_accept_rate": "0.01", "false_accept_wilson_lo": "0.005",
     "false_accept_wilson_hi": "0.02",
     "false_reject_rate": "0.2", "false_reject_wilson_lo": "0.18",
     "false_reject_wilson_hi": "0.22",
     "touches_rate": "0.5", "touches_wilson_lo": "0.45",
     "touches_wilson_hi": "0.55"},
]


def test_dial_curves_sorted_and_banded():
    curves = dial_curves(ROWS)
    assert [c["metric"] for c in curves] == ["false_accept", "false_reject", "touches"]
    fa = curves[0]
    assert fa["viewBox"] == "0 0 200 60"
    assert [p["threshold"] for p in fa["points"]] == [0.6, 0.9]
    assert fa["band"][0] == "polygon"
    assert len(fa["band"][3].split()) == 4
    assert all(0 <= y <= 60 for _, y in fa["band"][1] + fa["band"][2])


def test_chart_payload_uses_small_multiples():
    payload = chart_payload({"crop-verification/telehandler": ROWS})
    assert len(payload["dials"]) == 3
    assert {t["row"] for t in payload["multiples"]} == {0}
    assert all(t["title"] for t in payload["multiples"])


def test_dial_curves_skips_non_numeric_thresholds():
    rows = ROWS + [{"arm": "arm-b", "column": "twins-allowed", "threshold": "abc",
                    "false_accept_rate": "0.5", "false_accept_wilson_lo": "0.4",
                    "false_accept_wilson_hi": "0.6"}]
    curves = dial_curves(rows)
    assert [p["threshold"] for p in curves[0]["points"]] == [0.6, 0.9]
