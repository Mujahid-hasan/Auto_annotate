import csv
from dashboard import config
from dashboard.metrics import load_scores, load_curve, metric_index


def test_load_scores_exact_committed_value():
    points = load_scores(config.SCORES_FILES["crop-verification/telehandler"])
    fa = [p for p in points if p["path"].endswith("decision_1pct/false_accept")
          and p["arm"] == "arm-b" and p["column"] == "twins-allowed"]
    assert fa[0]["numerator"] == 0
    assert fa[0]["denominator"] == 201
    assert fa[0]["rate"] == 0.0
    assert fa[0]["wilson95"] == [0.0, 0.018754003093121707]


def test_load_curve_keeps_every_row():
    path = config.CURVE_FILES["crop-verification/telehandler"]
    with path.open(newline="", encoding="utf-8") as handle:
        expected = len(list(csv.DictReader(handle)))
    assert len(load_curve(path)) == expected


def test_metric_index_keys():
    points = load_scores(config.SCORES_FILES["crop-verification/mixer"])
    index = metric_index(points)
    assert any(k.startswith("arms/arm-a/strict/") for k in index)
    assert all(0.0 <= p["rate"] <= 1.0 for p in points if p["rate"] is not None)
