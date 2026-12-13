"""API contracts for the five Results/System page endpoints (slice 7).

Every endpoint the pages read is exercised here: the ranking and analysis
views, the export options/preview/write additions, the logs tail (view, range
filtering, history skip, sources) and the controls view. The invariants that
matter: existing keys are unchanged, the added views contain no placeholder
string, the export size is the real written size, and the logs tail never hashes
the artifacts when history is off.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from dashboard import classifier, config, exporters, logs, settings
from dashboard.app import app

client = TestClient(app)

BANNED = ("null", "not_measured", "NaN", "undefined")


def assert_clean(payload):
    text = json.dumps(payload)
    for word in BANNED:
        assert word not in text, word


def classifier_row(model, table="primary", seed=1337, ap=None, label=None, **metrics):
    values = dict(metrics)
    if ap is not None:
        values["AP_PR_AUC"] = ap
    return {"model": model, "table": table, "seed": seed, "in_flight": False,
            "label": label, "metrics": values, "provenance": {}}


def gate_failed_row(model, reasons, seed=1337, ap=0.9, table="primary"):
    row = classifier_row(model, table=table, seed=seed, ap=ap)
    row["gate"] = {"passed": False, "failures": list(reasons), "version": "gate-v1"}
    return row


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    """A tmp results file read by the real adapter, tmp audit/log/export roots."""
    root = tmp_path / "model_comparison"
    payload = {
        "status": "complete",
        "class": "excavator",
        "baseline": {"model": "resnet18", "label": "current baseline"},
        "split_id": "8c545820d0e0270288c00a076c2515aa0180b2e6fb48386e5c0bf5751e9c7723",
        "generated_at": "2026-11-27T07:02:12Z",
        "n_seeds": 2,
        "metric_estimators": {"AP": {"name": "pinned step-AP v1",
                                     "sklearn_equivalent": "average_precision_score"}},
        "rows": [
            classifier_row("resnet18", seed=1337, ap=0.30, label="current baseline",
                           F1=0.5, ROC_AUC=0.62, MCC=None,
                           confusion_matrix={"pooled": {"TP": 8, "FP": 2, "FN": 1, "TN": 9}}),
            classifier_row("resnet18", seed=1338, ap=0.20, label="current baseline",
                           F1=0.4, ROC_AUC=0.55),
            classifier_row("beit_base", seed=1337, ap=0.25, F1=0.6, ROC_AUC=0.7),
            classifier_row("beit_base", seed=1338, ap=0.35, F1=0.7, ROC_AUC=0.8),
            classifier_row("resnet50", "secondary", seed=1337, ap=0.40,
                           label="secondary: tuned resnet50, 2-layer head"),
            gate_failed_row("swin_t", ["AP below chance", "site floor"]),
        ],
        "pr_curves": {"beit_base|primary|1337": [{"precision": 0.5, "recall": 0.5}],
                      "beit_base|primary|1338": [{"precision": 0.6, "recall": 0.4}]},
        "confusion_matrices": {"beit_base|primary|1337": {
            "pooled": {"TP": 10, "FP": 20, "FN": 30, "TN": 40}}},
        "latency": {"beit_base|primary|1337": {"p50_ms": 5.0, "p90_ms": 6.0}},
        "vram": {"beit_base|primary|1337": {"peak_allocated_MiB": 100.0,
                                           "peak_reserved_MiB": 200.0}},
    }
    path = root / "excavator" / "results.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    real_load = classifier.load_results
    monkeypatch.setattr(classifier, "load_results",
                        lambda *a, **k: real_load(root))
    monkeypatch.setattr(classifier, "load_progress", lambda *a, **k: None)
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    monkeypatch.setattr(config, "REPORTS", tmp_path / "reports")
    return tmp_path


# --- /api/classifier/ranking -------------------------------------------------

def test_ranking_endpoint_returns_the_ranked_view(hermetic):
    response = client.get("/api/classifier/ranking")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "data"
    assert "models ranked by AP" in body["headline"]
    assert body["metric_sentence"].startswith("AP (average precision)")
    assert [row["model"] for row in body["ranking"]] == ["beit_base", "resnet18"]
    assert body["chart"]["rows"][0]["is_baseline"] is True
    assert body["baseline"]["model"] == "resnet18"
    assert body["baseline"]["ap_text"] == "0.250"
    assert [column["id"] for column in body["columns"]] == [
        "AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["secondary"][0]["model"] == "resnet50"
    assert body["provenance"]["results_file"] == "results.json"
    # Extra metrics: only what the rows record, mean over seeds.
    metric_ids = [column["id"] for column in body["metrics_table"]["columns"]]
    assert metric_ids == ["F1", "ROC_AUC", "accuracy"]
    by_model = {row["model"]: row for row in body["metrics_table"]["rows"]}
    assert by_model["beit_base"]["values"]["F1"] == "0.650"
    assert by_model["resnet18"]["values"]["accuracy"] == "0.850"
    # The gate-failed model stays visible with its reasons and is not ranked.
    assert [entry["model"] for entry in body["failed"]] == ["swin_t"]
    assert body["failed"][0]["reasons"] == ["AP below chance", "site floor"]
    assert body["failed"][0]["tag"] == "Failed"
    assert "swin_t" not in [row["model"] for row in body["ranking"]]
    assert_clean(body)


def test_ranking_endpoint_teaches_when_no_results_exist(hermetic, monkeypatch):
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: None)
    body = client.get("/api/classifier/ranking").json()
    assert body["state"] == "empty"
    assert body["empty"]["what"] and body["empty"]["actions"]
    assert_clean(body)


# --- /api/classifier/analysis ------------------------------------------------

def test_analysis_endpoint_consolidates_one_model(hermetic):
    response = client.get("/api/classifier/analysis")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "data"
    assert body["header"]["model"] == "beit_base"
    assert [series["label"] for series in body["pr"]["series"]] == [
        "Seed 1337", "Seed 1338"]
    assert body["confusion"]["blocks"][0]["name"] == "Pooled over seeds"
    assert [row["seed"] for row in body["per_seed"]["rows"]] == ["1337"]
    for title in (body["pr"]["title"], body["confusion"]["title"],
                  body["latency"]["title"], body["vram"]["title"]):
        assert "|" not in title
    assert_clean(body)


def test_analysis_endpoint_selects_the_named_model(hermetic):
    body = client.get("/api/classifier/analysis", params={"model": "resnet18"}).json()
    assert body["header"]["model"] == "resnet18"
    # The unknown model falls back to the top-ranked one, never a blank view.
    fallback = client.get("/api/classifier/analysis", params={"model": "nope"}).json()
    assert fallback["header"]["model"] == "beit_base"


# --- /api/export ------------------------------------------------------------

def test_export_options_come_from_the_server(hermetic):
    (hermetic / "events.jsonl").write_text(json.dumps({
        "ts": "2026-12-10T07:00:00+00:00", "action": "export", "status": "ok",
        "source": "logs", "format": "json", "rows": 3,
        "destination": "reports/exports/logs-a.json"}) + "\n", encoding="utf-8")
    response = client.get("/api/export/options")
    assert response.status_code == 200
    body = response.json()
    assert [source["value"] for source in body["sources"]] == [
        "classifier", "annotation", "infer", "logs"]
    assert body["defaults"]["source"] == "logs"
    assert body["defaults"]["format"] == "json"
    assert body["filters"]["infer"][0]["values"]
    assert body["recent"][0]["destination"].endswith("logs-a.json")
    # The destination is rendered once, in the preview; the page no longer
    # prints the exports folder as a second copy of it.
    assert "destination_root" not in body
    assert body["notes"] == ["Nothing is written until you confirm the preview."]
    assert_clean(body)


def test_export_preview_size_is_the_written_size(hermetic):
    options = {"source": "logs", "filter_field": None, "filter_value": None,
               "format": "csv"}
    preview = client.post("/api/export/preview", json=options)
    assert preview.status_code == 200
    body = preview.json()
    # The existing contract keys are unchanged...
    assert {"status", "columns", "row_count", "destination", "sha256",
            "warning"} <= set(body)
    # ...and the additions are the exact size plus its formatted label.
    assert body["size_bytes"] > 0
    assert body["size_label"].endswith("KB") or body["size_label"].endswith("B")
    assert body["view"]["state"] == "empty"  # no log files seeded: zero rows
    assert body["view"]["columns"]["count"] == len(body["columns"])
    # The legacy keys keep their exact shape (warning may be null); the view
    # the page renders never carries a placeholder.
    assert_clean(body["view"])

    written = client.post("/api/export", json=dict(
        options, sha256=body["sha256"], confirm=True))
    assert written.status_code == 200
    result = written.json()
    assert result["status"] == "ok"
    assert result["view"]["state"] == "written"
    assert result["view"]["headline"].startswith("Wrote ")
    from pathlib import Path
    assert Path(body["destination"]).stat().st_size == body["size_bytes"]


def test_export_preview_view_lists_rows_columns_and_destination(hermetic):
    (hermetic / "reports" / "phase0" / "telehandler").mkdir(parents=True)
    (hermetic / "reports" / "phase0" / "telehandler" / "discovery.jsonl").write_text(
        json.dumps({"crop_id": "c1", "arm": "arm-a", "ts": "2026-11-25T00:00:00+00:00",
                    "prompt_tokens": 10, "raw": json.dumps({"verdict": "good"})}) + "\n",
        encoding="utf-8")
    body = client.post("/api/export/preview", json={
        "source": "logs", "filter_field": None, "filter_value": None,
        "format": "json"}).json()
    view = body["view"]
    assert view["state"] == "ready"
    assert view["headline"].startswith("1 rows · 7 columns · ")
    assert view["destination"].endswith(".json")
    assert view["hash"] == body["sha256"]
    assert view["write_label"] == "Write 1 rows"
    assert_clean(view)


# --- /api/logs --------------------------------------------------------------

def _seed_logs(tmp_path):
    run = tmp_path / "reports" / "phase0" / "telehandler"
    run.mkdir(parents=True)
    now = datetime.now(timezone.utc)
    rows = [
        {"crop_id": "old", "ts": (now - timedelta(days=3)).isoformat(),
         "raw": json.dumps({"verdict": "good"})},
        {"crop_id": "new", "ts": now.isoformat(), "raw": json.dumps({"verdict": "bad"})},
    ]
    (run / "discovery.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    (run / "discovery_console.log").write_text(
        "  50/823 c0066 arm-a: prompt=938 completion=105 latency=1.2107s json_ok=True\n",
        encoding="utf-8")


def test_logs_endpoint_keeps_raw_keys_and_carries_the_view(hermetic):
    _seed_logs(hermetic)
    response = client.get("/api/logs", params={"tail": 10})
    assert response.status_code == 200
    body = response.json()
    assert {"logs", "history", "view"} <= set(body)
    view = body["view"]
    assert view["state"] == "data"
    assert view["range"]["value"] == "all"
    assert view["count_text"].startswith("3 entries")
    assert view["sources"] == ["discovery.jsonl", "discovery_console.log"]
    assert_clean(view)


def test_logs_time_range_filters_server_side_and_keeps_undated_rows_out(hermetic):
    _seed_logs(hermetic)
    body = client.get("/api/logs", params={"tail": 10, "range": "24h"}).json()
    crops = [row.get("crop") for row in body["logs"]]
    assert crops == ["new"]  # the 3-day-old row and the undated console line are hidden
    assert any("console line" in note for note in body["view"]["notes"])
    assert client.get("/api/logs", params={"range": "nope"}).status_code == 400


def test_logs_tail_skips_the_artifact_hashing_when_history_is_off(hermetic, monkeypatch):
    _seed_logs(hermetic)
    def boom():
        raise AssertionError("run_history must not be called for the live tail")
    monkeypatch.setattr(logs, "run_history", boom)
    body = client.get("/api/logs", params={"tail": 10, "history": "false"}).json()
    assert body["history"] == []
    assert body["logs"]


def test_logs_sources_endpoint_lists_the_artifacts(hermetic):
    _seed_logs(hermetic)
    body = client.get("/api/logs/sources").json()
    assert body["state"] == "data"
    assert len(body["rows"]) == 2
    assert body["rows"][0]["file"]
    assert body["rows"][0]["size"]
    assert body["rows"][0]["sha"]
    assert_clean(body)


# --- /api/controls ----------------------------------------------------------

def test_controls_endpoint_returns_grouped_named_actions(hermetic):
    (hermetic / "events.jsonl").write_text(json.dumps({
        "ts": "2026-12-10T07:00:00+00:00", "action": "execute",
        "target": "start_annotate", "result": "ok"}) + "\n", encoding="utf-8")
    response = client.get("/api/controls")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ready"
    names = [action["name"] for group in body["groups"] for action in group["actions"]]
    assert "Stop annotation" in names and "Launch GPU" in names
    assert "Refresh GPU status" in names
    danger = next(group for group in body["groups"] if group["danger"])
    assert {action["id"] for action in danger["actions"]} == {
        "release_gpu", "stop_annotate", "cancel"}
    assert body["history"]["rows"]
    assert body["history"]["rows"][0]["href"].startswith("/runs?")
    assert_clean(body)


def test_controls_preview_carries_the_words_view_and_still_executes(hermetic, monkeypatch):
    from dashboard import actions
    from types import SimpleNamespace
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: SimpleNamespace(returncode=0,
                                                          stdout="ok", stderr=""))
    preview = client.post("/api/workflows/controls/preview",
                          json={"action": "gpu_status", "options": {}})
    assert preview.status_code == 200
    body = preview.json()
    assert body["view"]["headline"] == "Will run: Refresh GPU status"
    assert body["view"]["read_only"] is True
    assert body["view"]["sha256"] == body["preview_sha256"]
    # The view is display-only: sending the preview back without it executes.
    clean = {key: value for key, value in body.items() if key != "view"}
    done = client.post("/api/workflows/controls/execute",
                       json={"preview": clean, "confirm": True})
    assert done.status_code == 200
    assert done.json()["view"]["state"] == "ok"
