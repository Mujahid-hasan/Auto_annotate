from dashboard.charts import sparkline, progress_segments, wilson_band, small_multiples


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


def test_small_multiples_max_three_per_row():
    tiles = small_multiples([("arm-a", [1, 2]), ("arm-b", [2, 3]),
                             ("arm-c", [3, 4]), ("arm-d", [4, 5])])
    assert len(tiles) == 4
    assert tiles[0]["row"] == 0 and tiles[3]["row"] == 1
