"""Hermetic tests for the FastAPI control-panel app."""

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.sse import EventSourceResponse
from fastapi.testclient import TestClient

from dashboard import (actions, classifier, config, exporters, gpu_telemetry,
                        operators, progress as progress_mod, routes, runs, state)
from dashboard.app import app
from dashboard.classifier import any_progress_running as real_any_progress_running
from dashboard.classifier import load_results as real_load_results
from dashboard.classifier import load_progress as real_load_progress
from dashboard.classifier import DISPLAY_METRICS, PROGRESS_LABEL

client = TestClient(app)


@pytest.fixture(autouse=True)
def hermetic_dashboard(monkeypatch, tmp_path):
    """Replace every live adapter with a local fake; keep audit writes in tmp_path.

    snapshot() would otherwise issue an HTTP GET to the remote server and run
    schtasks via subprocess. The classifier reader and action gateway would
    otherwise read/writes files inside the repository.
    """
    # The real server_snapshot stays in the path; only the network probe is
    # faked (and primed once), so its fields and age semantics are under test.
    probe = state.ServerProbe(probe=lambda url: True, spawn=lambda fn: fn())
    probe.check(config.SERVER_URL)
    monkeypatch.setattr(state, "SERVER_PROBE", probe)
    monkeypatch.setattr(
        state, "task_snapshot",
        lambda *a, **k: {"annotate_full": {"state": "Absent"},
                         "annotate_verify150": {"state": "Absent"}},
    )
    monkeypatch.setattr(state, "lock_snapshot",
                        lambda *a, **k: {"state": "free", "owner": None})
    monkeypatch.setattr(state, "gpu_snapshot",
                        lambda *a, **k: {"ts": None, "gpus": [], "age_s": None})
    monkeypatch.setattr(state, "write_gpu_snapshot", lambda *a, **k: {
        "ts": "2026-11-25T00:00:00+00:00", "nvidia_smi": "1, 4 MiB\n2, 4 MiB"})
    monkeypatch.setattr(state, "progress_from_file", lambda *a, **k: {
        "done": 2, "planned": k.get("planned", 4), "tokens": 330, "tokens_per_s": 5.5,
        "eta_s": 60.0, "latency_p50": 2.0, "latency_p95": 2.9, "latency_max": 3.0,
        "stalled": False, "source": "fake://progress.jsonl",
        "rate_basis": "row timestamps", "last_write": "2026-11-25T00:01:00+00:00",
    })

    row = {"table": "primary", "label": "candidate", "in_flight": False,
           "provenance_view": {k: "not recorded" for k in (
               "checkpoint_sha256", "library_versions", "split_id",
               "source_path", "source_sha256")}}
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: {
        "status": "complete", "rows": [row], "primary": [row], "secondary": [],
        "source_path": "fake://results.json", "source_sha256": "0" * 64,
    })
    # Both classifier readers are patched so unrelated tests stay hermetic;
    # raising=True makes a renamed or missing reader fail loudly. The real
    # functions are captured at module scope above (insight #84).
    monkeypatch.setattr(classifier, "load_progress", lambda *a, **k: None, raising=True)
    monkeypatch.setattr(classifier, "all_progress", lambda *a, **k: [], raising=True)
    # The Progress run selector reads every discovered run attempt; the real
    # roots would leak this machine's worktrees into the test.
    monkeypatch.setattr(classifier, "run_attempts", lambda *a, **k: [], raising=True)
    monkeypatch.setattr(classifier, "any_progress_running", lambda *a, **k: False, raising=True)

    monkeypatch.setattr("dashboard.app.config.EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(config, "GPU_HISTORY_PATH", tmp_path / "gpu_history.jsonl")
    monkeypatch.setattr(config, "OPERATOR_STATE_PATH", tmp_path / "operator_state.json")

    # No test reaches the network: the HTTP agent is unreachable by default,
    # so SSH-fallback tests must opt in explicitly.
    def no_agent(host, **kwargs):
        raise gpu_telemetry.AgentUnreachable("agent offline in tests")
    monkeypatch.setattr(gpu_telemetry, "fetch_status", no_agent)


def test_health_and_static():
    assert client.get("/api/status").json()["ok"] is True
    assert client.get("/").status_code == 200


def test_favicon_is_served_and_linked_from_every_page():
    # Slice 8: no page load 404s on the icon.
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/favicon.svg").status_code == 200
    for page in routes.PAGES:
        html = routes.page_path(page).read_text(encoding="utf-8")
        assert 'rel="icon"' in html, page["page_file"]
        assert "/static/favicon.svg" in html, page["page_file"]

def test_state_and_metrics_endpoints():
    state_payload = client.get("/api/state").json()
    assert "lock" in state_payload and "server" in state_payload and "gpu" in state_payload
    metrics = client.get("/api/metrics").json()
    assert "crop-verification/telehandler" in metrics


def test_state_server_status_carries_its_age():
    # Slice 8: the probe is cached, so the payload states when it was checked.
    server = client.get("/api/state").json()["server"]
    assert set(server) == {"url", "port", "healthy", "checked_at", "age_s", "stale"}
    assert server["url"] == config.SERVER_URL and server["port"] == config.SERVER_PORT
    assert server["healthy"] is True
    assert server["checked_at"] and server["age_s"] >= 0
    assert server["stale"] is False


def test_state_server_status_labels_a_stale_answer(monkeypatch):
    clock = {"now": "2026-12-10T07:00:00+00:00"}
    probe = state.ServerProbe(probe=lambda url: False, spawn=lambda fn: fn(),
                              now=lambda: clock["now"])
    probe.check(config.SERVER_URL)  # one answer, stamped in the past
    clock["now"] = "2026-12-10T08:00:00+00:00"
    monkeypatch.setattr(state, "SERVER_PROBE", probe)
    server = client.get("/api/state").json()["server"]
    assert server["healthy"] is False      # the last answer is still shown ...
    assert server["stale"] is True         # ... and labelled as old
    assert server["age_s"] > state.PROBE_TTL_S


def test_state_server_status_never_guesses_before_the_first_answer(monkeypatch):
    queued = []
    probe = state.ServerProbe(probe=lambda url: True, spawn=queued.append)
    monkeypatch.setattr(state, "SERVER_PROBE", probe)
    server = client.get("/api/state").json()["server"]
    assert server["healthy"] is None and server["checked_at"] is None
    assert server["age_s"] is None and server["stale"] is True
    assert len(queued) == 1  # exactly one background probe was started

def test_classifier_endpoint():
    data = client.get("/api/classifier").json()
    assert data["status"] in ("running", "complete", "failed", "unavailable")


def test_classifier_endpoint_exposes_provenance():
    data = client.get("/api/classifier").json()
    assert "split_id" in data
    assert "provenance_view" in data["primary"][0]


def test_classifier_endpoint_exposes_full_amendment_payload():
    data = client.get("/api/classifier").json()
    expected = {"progress", "progress_label", "primary_aggregate",
                "secondary_aggregate", "metric_columns", "wording",
                "ap_estimator", "split_id", "n_seeds", "baseline",
                "primary", "secondary", "scored", "in_flight",
                "status", "message", "source_path", "source_sha256"}
    assert expected <= set(data)
    assert tuple(data["metric_columns"]) == DISPLAY_METRICS  # JSON serialises tuples as lists
    assert data["progress_label"] == PROGRESS_LABEL
    assert data["wording"] == "for this grouped split"
    assert "provenance_view" in data["primary"][0]


def test_progress_endpoint():
    data = client.get("/api/progress").json()
    assert data["done"] == 2 and data["eta_s"] == 60.0
    assert "lock" in client.get("/api/state").json()
    assert client.get("/api/progress", params={"planned": 0}).status_code == 422
    assert client.get("/api/progress", params={"planned": 100001}).status_code == 422
    assert client.get("/api/progress", params={"planned": 7}).json()["planned"] == 7


def test_progress_endpoint_keeps_raw_keys_and_carries_the_view(monkeypatch):
    # The Progress page reads the server-built view from the same payload; the
    # raw keys other pages use must stay untouched.
    view = progress_mod.build_progress_view(
        [{"n_bad_status": 1, "bad_replies": []}, {"n_bad_status": 0, "bad_replies": []}],
        {"done": 2, "planned": 4, "tokens": 330, "tiles_ok": 2, "tiles_expected": 2,
         "errors": 1, "quarantine": 0, "last_frame": "f2.jpg"},
        now_ts="2026-11-25T00:01:00+00:00")
    fake = {"done": 2, "planned": 4, "eta_s": 60.0, "latency_p50": None,
            "source": "fake://progress.jsonl", "view": view}
    monkeypatch.setattr(state, "progress_from_file", lambda *a, **k: dict(fake))
    data = client.get("/api/progress").json()
    assert data["done"] == 2 and data["eta_s"] == 60.0
    assert data["view"] == view
    assert "freshness" in data["view"] and data["view"]["freshness"]["state"]
    text = json.dumps(data["view"])
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text, banned


def test_progress_runs_endpoint_lists_runs_and_selects_one():
    # The run selector: the annotation run always, classifier runs from their
    # own progress files, and the selection is server-side (?run=).
    data = client.get("/api/progress/runs").json()
    assert data["title"] == "All runs"
    assert [entry["id"] for entry in data["entries"]] == ["annotation"]
    assert data["entries"][0]["selected"] is True
    keys = [fact["key"] for fact in data["entries"][0]["facts"]]
    assert keys[:5] == ["Elapsed runtime", "Estimated finish", "Throughput",
                        "Epoch", "Last update"]
    # Machine telemetry rows exist only for a live attempt.
    hardware = [key for key in keys if key in ("GPUs in use", "VRAM used", "RAM used")]
    assert bool(hardware) == bool(data["entries"][0]["active"]), keys
    assert data["summary"]["text"] == "1 run · 0 running · 0 hidden"
    assert "one annotation job at a time" in data["summary"]["note"]
    # The run list is grouped per experiment; the annotation log is one attempt.
    assert [group["id"] for group in data["groups"]] == ["annotation:log"]
    attempt = data["groups"][0]["attempts"][0]
    assert attempt["id"] == "annotation" and attempt["selected"] is True
    assert attempt["started_text"] == "Start not recorded"
    text = json.dumps(data)
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text, banned


def test_progress_runs_endpoint_classifier_entries_are_selectable(monkeypatch):
    now = state.now()
    monkeypatch.setattr(classifier, "run_attempts", lambda *a, **k: [
        {"class": "excavator", "status": "running",
         "started_at": now, "updated_at": now,
         "current_epoch": 4, "epochs_total": 8,
         "seeds_completed": 1, "seeds_total": 3,
         "current_model": "siglip2_b16", "stage": "train"}])
    chosen = client.get("/api/progress/runs", params={"run": "classifier:excavator"}).json()
    # The active run is listed first, then the annotation run.
    assert [entry["id"] for entry in chosen["entries"]] == [
        "classifier:excavator", "annotation"]
    assert [entry["id"] for entry in chosen["entries"] if entry["selected"]] == [
        "classifier:excavator"]
    assert chosen["summary"]["active_count"] == 1
    assert chosen["now"]["state"] == "active"
    # One dropdown per experiment, the active attempt's group open.
    assert [group["id"] for group in chosen["groups"]] == [
        "classifier:excavator", "annotation:log"]
    assert chosen["groups"][0]["open"] is True
    assert chosen["groups"][0]["attempts"][0]["id"] == "classifier:excavator"
    assert chosen["groups"][0]["attempts"][0]["active"] is True
    card = chosen["now"]["cards"][0]
    assert card["bar"]["percent"] == 50  # (1 seed * 8 + 4) / (3 * 8)
    assert "siglip2_b16" in card["model_text"]
    # An unknown id falls back to the first entry instead of selecting nothing.
    fallback = client.get("/api/progress/runs", params={"run": "nope"}).json()
    assert [entry["id"] for entry in fallback["entries"] if entry["selected"]] == [
        "classifier:excavator"]


def test_progress_curves_endpoint_returns_two_quality_charts_and_catalog():
    response = client.get("/api/progress/curves")
    assert response.status_code == 200, response.text
    data = response.json()
    assert [c["id"] for c in data["charts"]] == ["false-accept", "false-reject"]
    for chart in data["charts"]:
        assert chart["kind"] == "line"
        assert chart["question"].endswith("?")
        assert chart["x"]["label"] == "Score threshold"
        assert chart["y"]["ticks"] and chart["series"]
        assert chart["legend"] and all(item["label"] for item in chart["legend"])
    # The 1% decision line is drawn from the backend dial, never hardcoded UI copy.
    assert data["charts"][0]["refs"] == [
        {"value": 0.01, "label": "1% false-accept limit"}]
    assert data["charts"][1]["refs"] == []
    # The curves are reference data: their section and every chart name the
    # runs they came from and their age (never presented as live).
    assert "Telehandler recorded" in data["reference"]["text"]
    assert "not live progress" in data["reference"]["text"]
    assert isinstance(data["reference"]["stale"], bool)
    assert all(chart["reference"]["badge"] == "REFERENCE"
               for chart in data["charts"])
    drill = data["drilldown"]
    assert drill["cap"] == 12 and len(drill["entries"]) > drill["cap"]
    assert set(drill["filters"]) == {"metric", "arm", "column"}
    text = json.dumps(data)
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text, banned

def test_preview_and_confirm_refusal():
    p = client.post("/api/actions/preview", json={"action": "release_gpu"}).json()
    assert len(p["preview_sha256"]) == 64
    r = client.post("/api/actions/execute", json={"preview": p, "confirm": False})
    assert r.status_code == 400


def test_stream_first_event():
    # The endpoint's generator loops forever, so do not run it through
    # client.stream(): pulling one item and closing it directly is bounded.
    route = next(r for r in app.routes if getattr(r, "path", None) == "/api/stream")
    assert route.response_class is EventSourceResponse

    async def first_event():
        gen = route.endpoint()
        try:
            return await gen.__anext__()
        finally:
            await gen.aclose()

    payload = asyncio.run(first_event())
    assert "lock" in payload and "server" in payload and "gpu" in payload
    assert "progress" in payload


def test_preview_rejects_missing_and_invalid_action():
    assert client.post("/api/actions/preview", json={}).status_code == 400
    assert client.post("/api/actions/preview", json={"action": "rm_rf"}).status_code == 400
    # Unhashable input must not escape the allowlist check as a 500/TypeError.
    assert client.post("/api/actions/preview", json={"action": ["release_gpu"]}).status_code == 400


def test_execute_rejects_missing_preview():
    r = client.post("/api/actions/execute", json={})
    assert r.status_code == 400
    assert "preview" in r.json()["detail"]


def test_unknown_curve_key_is_bad_request():
    r = client.get("/api/curve", params={"key": "not-a-curve"})
    assert r.status_code == 400


def test_events_tail_is_bounded():
    assert client.get("/api/events", params={"tail": 0}).status_code == 422
    assert client.get("/api/events", params={"tail": 1001}).status_code == 422
    assert client.get("/api/events", params={"tail": 1000}).status_code == 200


def test_logs_endpoint_separate_from_events():
    data = client.get("/api/logs").json()
    # Slice 7 adds the formatted view (and the undated count); the raw keys
    # are unchanged.
    assert {"logs", "history"} <= set(data)
    assert data["view"]["state"] in ("data", "empty")
    assert client.get("/api/logs", params={"range": "nope"}).status_code == 400
    assert client.get("/api/events").status_code == 200


def test_classifier_endpoint_excludes_in_flight_from_tables(monkeypatch, tmp_path):
    # Build the running-shaped result through the real adapter so that
    # primary/secondary are whatever the adapter derives, then serve it.
    payload = {
        "class": "excavator", "status": "running",
        "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 2, "metrics": {},
             "in_flight": True, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    }
    root = tmp_path / "results"
    path = root / "excavator" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    adapter_result = real_load_results(root)
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: adapter_result)

    data = client.get("/api/classifier").json()
    assert data["status"] == "running"
    assert data["primary"] == []
    assert data["secondary"] == []
    assert len(data["in_flight"]) == 1
    assert data["in_flight"][0]["model"] == "resnet50"


def test_charts_endpoint_returns_real_dials():
    data = client.get("/api/charts").json()
    assert "dials" in data and "multiples" in data
    assert all("band" in d for d in data["dials"])
    assert len(data["dials"]) > 0
    assert data["dials"][0]["points"] and data["dials"][0]["band"][3]
    assert data["progress"]["done"] == 2


def test_preview_open_gate_and_rejects_bad_stage():
    p = client.post("/api/actions/preview", json={
        "action": "open_gate", "options": {"class": "telehandler", "gate": "07-verdict"},
    }).json()
    assert p["answer_file"].endswith("answers.txt")
    assert p["argv"] is None
    assert client.post("/api/actions/preview", json={
        "action": "start_annotate", "options": {"stage": "drop-tables"},
    }).status_code == 400
    r = client.post("/api/actions/preview", json={"action": "resume_last_frame"})
    assert r.json()["checks"]["done"] == 2


def test_gpu_owner_guard_blocks_gpu_actions_while_classifier_running(monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(classifier, "any_progress_running",
                        lambda *a, **k: True, raising=True)
    for action in ("launch_gpu", "release_gpu"):
        p = client.post("/api/actions/preview", json={"action": action})
        assert p.status_code == 409, p.text
        assert "classifier run in progress" in p.json()["detail"]
        payload = actions.preview(action, config.EVENTS_PATH)
        r = client.post("/api/actions/execute", json={"preview": payload, "confirm": True})
        assert r.status_code == 409, r.text
        assert "classifier run in progress" in r.json()["detail"]
    assert calls == []


def test_gpu_owner_guard_leaves_other_actions_alone(monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(classifier, "any_progress_running",
                        lambda *a, **k: True, raising=True)
    for action in ("gpu_status", "cancel", "resume_last_frame",
                   "start_annotate", "stop_annotate"):
        assert client.post("/api/actions/preview", json={"action": action}).status_code == 200
    # open_gate stays display-only: no subprocess, no gate answer file written.
    answer = (config.REPORTS / config.EXPERIMENT / "telehandler" / "gates"
              / "07-verdict" / "answers.txt")
    before = answer.read_bytes() if answer.exists() else None
    gate = client.post("/api/actions/preview", json={
        "action": "open_gate", "options": {"class": "telehandler", "gate": "07-verdict"},
    }).json()
    assert client.post("/api/actions/execute",
                       json={"preview": gate, "confirm": True}).status_code == 200
    assert calls == []
    after = answer.read_bytes() if answer.exists() else None
    assert after == before


def test_gpu_owner_guard_allows_when_progress_not_running(monkeypatch):
    monkeypatch.setattr(classifier, "any_progress_running",
                        lambda *a, **k: False, raising=True)
    assert client.post("/api/actions/preview", json={"action": "launch_gpu"}).status_code == 200
    assert client.post("/api/actions/preview", json={"action": "release_gpu"}).status_code == 200


def test_gpu_owner_guard_blocks_when_runner_lock_held(monkeypatch):
    monkeypatch.setattr(state, "lock_snapshot",
                        lambda *a, **k: {"state": "held", "owner": "operator"})
    r = client.post("/api/actions/preview", json={"action": "launch_gpu"})
    assert r.status_code == 409
    assert "lock" in r.json()["detail"].lower()


def test_preview_refuses_path_like_options_at_trust_boundary(tmp_path):
    attacker = tmp_path / "ATTACKER.jsonl"
    r = client.post("/api/actions/preview", json={
        "action": "launch_gpu", "options": str(attacker),
    })
    assert r.status_code == 400
    assert not attacker.exists()


def test_gpu_owner_guard_blocks_execute_when_runner_lock_held(monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(state, "lock_snapshot",
                        lambda *a, **k: {"state": "held", "owner": "operator"})
    payload = actions.preview("launch_gpu", config.EVENTS_PATH)
    r = client.post("/api/actions/execute", json={"preview": payload, "confirm": True})
    assert r.status_code == 409
    assert "lock" in r.json()["detail"].lower()
    assert calls == []


def test_gpu_owner_guard_fails_closed_when_reader_raises(monkeypatch):
    def broken_reader(*a, **k):
        raise RuntimeError("progress reader unavailable")

    monkeypatch.setattr(classifier, "any_progress_running", broken_reader, raising=True)
    r = client.post("/api/actions/preview", json={"action": "launch_gpu"})
    assert r.status_code == 409, r.text
    assert "reader unavailable" in r.json()["detail"]
    assert client.post("/api/actions/preview", json={"action": "gpu_status"}).status_code == 200


def test_gpu_owner_guard_bridge_when_reader_absent(monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    monkeypatch.delattr(classifier, "any_progress_running", raising=True)
    assert client.post("/api/actions/preview", json={"action": "gpu_status"}).status_code == 200
    p = client.post("/api/actions/preview", json={"action": "launch_gpu"})
    assert p.status_code == 409, p.text
    assert "reader unavailable" in p.json()["detail"]
    r = client.post("/api/actions/execute", json={"preview": actions.preview(
        "launch_gpu", config.EVENTS_PATH), "confirm": True})
    assert r.status_code == 409, r.text
    assert "reader unavailable" in r.json()["detail"]
    assert calls == []


def test_gpu_owner_guard_activates_with_real_progress_reader(monkeypatch, tmp_path):
    root = tmp_path / "results"
    path = root / "excavator" / "progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"status": "running"}), encoding="utf-8")
    # Import captured the real reader at module scope (insight #84), so this
    # exercises the getattr bridge in _gpu_owner_guard against real file input.
    monkeypatch.setattr(classifier, "any_progress_running",
                        lambda *a, **k: real_any_progress_running(root), raising=True)
    assert real_any_progress_running(root) is True
    r = client.post("/api/actions/preview", json={"action": "launch_gpu"})
    assert r.status_code == 409
    assert "classifier run in progress" in r.json()["detail"]


def test_gpu_owner_guard_allows_when_progress_failed(monkeypatch, tmp_path):
    root = tmp_path / "results"
    path = root / "excavator" / "progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(classifier, "any_progress_running",
                        lambda *a, **k: real_any_progress_running(root), raising=True)
    assert real_load_progress(root)["status"] == "failed"
    assert real_any_progress_running(root) is False

    p = client.post("/api/actions/preview", json={"action": "launch_gpu"})
    assert p.status_code == 200, p.text
    r = client.post("/api/actions/execute",
                    json={"preview": p.json(), "confirm": True})
    assert r.status_code == 200, r.text
    # Only the fake subprocess seam was exercised; no real process launched.
    assert calls and all(isinstance(argv, list) for argv in calls)


def test_gpu_owner_guard_scans_every_class_not_only_the_first(monkeypatch, tmp_path):
    """A completed class sorting first must not hide a running harness in another class."""
    root = tmp_path / "results"
    # "excavator" sorts before "telehandler" in glob order.
    first = root / "excavator" / "progress.json"
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text(json.dumps({"status": "complete"}), encoding="utf-8")
    second = root / "telehandler" / "progress.json"
    second.parent.mkdir(parents=True, exist_ok=True)
    second.write_text(json.dumps({"status": "running"}), encoding="utf-8")

    assert real_any_progress_running(root) is True
    monkeypatch.setattr(classifier, "any_progress_running",
                        lambda *a, **k: real_any_progress_running(root), raising=True)
    p = client.post("/api/actions/preview", json={"action": "launch_gpu"})
    assert p.status_code == 409, p.text
    assert "classifier run in progress" in p.json()["detail"]


def test_classifier_endpoint_exposes_spec_4_6_chart_fields():
    data = client.get("/api/classifier").json()
    for field in ("pr_curves", "confusion_matrices", "latency", "vram"):
        assert field in data
        assert isinstance(data[field], list)


def test_classifier_endpoint_serves_real_chart_payloads(monkeypatch, tmp_path):
    key = "resnet18|primary|1"
    payload = {
        "class": "excavator", "status": "complete",
        "rows": [{"model": "resnet18", "table": "primary", "seed": 1,
                  "in_flight": False, "metrics": {"AP": 0.7},
                  "provenance": {}}],
        "baseline": {"model": "resnet18"},
        "pr_curves": {key: {"points": [[0.0, 1.0], [1.0, 0.4]]}},
        "confusion_matrices": {key: {"pooled": {"TP": 1, "FP": 0, "FN": 0, "TN": 2},
                                     "per_site": {"site-a": {"TP": 1, "FP": 0,
                                                              "FN": 0, "TN": 2}}}},
        "latency": {key: {"p50": 10.0, "p90": 12.0, "p99": 15.0}},
        "vram": {key: {"alloc": 1000, "reserved": 1500}},
    }
    root = tmp_path / "results"
    path = root / "excavator" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    # real_load_results is captured at module scope, before the autouse
    # hermetic fixture shadows the module attribute (observation #84).
    adapter_result = real_load_results(root)
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: adapter_result)

    data = client.get("/api/classifier").json()
    for field in ("pr_curves", "confusion_matrices", "latency", "vram"):
        assert [entry["key"] for entry in data[field]] == [key]
    assert data["confusion_matrices"][0]["payload"]["per_site"]["site-a"]["TP"] == 1


# --- Operator-console endpoints (hermetic: no SSH, no network) ----------------

def test_operator_hosts_rows_carry_a_one_line_strip():
    """The shell strip reads this payload: plain words, never an internal value."""
    hosts = client.get("/api/operator/hosts").json()
    assert hosts
    for row in hosts:
        strip = row["strip"]
        assert set(strip) == {"name", "state", "detail"}
        assert strip["name"] == row["name"]
        assert strip["state"] in ("reachable", "unreachable")
        text = strip["name"] + strip["detail"]
        for banned in ("null", "not_measured", "MiB", " W"):
            assert banned not in text, (banned, text)


def test_operator_hosts_strip_omits_unknown_values():
    hosts = client.get("/api/operator/hosts").json()
    # No samples in this hermetic run: nothing may be invented for the GPUs.
    assert all(row["strip"]["detail"] == "" for row in hosts), hosts
    assert all(row["strip"]["state"] == "unreachable" for row in hosts), hosts


def test_operator_hosts_registry_and_connect_disconnect():
    hosts = client.get("/api/operator/hosts").json()
    assert [h["name"] for h in hosts] == ["megabeast", "bigbeast"]
    assert hosts[0]["gpu_indices"] == [0, 1, 2, 3, 4, 5]
    assert hosts[1]["gpu_indices"] == [0, 1]
    assert all(not h["connected"] for h in hosts)
    connected = client.post("/api/operator/hosts/bigbeast/connect").json()
    assert connected[1]["connected"] is True
    assert client.post("/api/operator/hosts/disconnect").json()[1]["connected"] is False
    assert client.post("/api/operator/hosts/not-a-host/connect").status_code == 400


def test_operator_two_hosts_connect_and_per_host_disconnect():
    client.post("/api/operator/hosts/megabeast/connect")
    client.post("/api/operator/hosts/bigbeast/connect")
    hosts = client.get("/api/operator/hosts").json()
    assert [h["connected"] for h in hosts] == [True, True]
    disconnected = client.post(
        "/api/operator/hosts/bigbeast/disconnect").json()
    assert [h["connected"] for h in disconnected] == [True, False]
    assert client.post("/api/operator/hosts/not-a-host/disconnect").status_code == 400


def test_operator_sample_polls_each_connected_host(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    client.post("/api/operator/hosts/bigbeast/connect")
    seen = []

    def fake_preview(action, **kwargs):
        seen.append(("preview", action))
        return {"action": action, "preview_sha256": "0" * 64}

    def fake_execute(preview, confirm, events_path=None, **kwargs):
        seen.append(("execute", preview["action"], confirm))
        stdout = ("0, 40 MiB, 1 %\n1, 4 MiB, 0 %\n" if "bigbeast" in preview["action"]
                  else "0, 4 MiB, 0 %\n1, 4 MiB, 0 %\n")
        return {"result": "ok", "stdout": stdout, "stderr": ""}

    monkeypatch.setattr("dashboard.app.do_preview", fake_preview)
    monkeypatch.setattr("dashboard.app.do_execute", fake_execute)
    # The explicit click is the only request that may spend SSH; the agent is
    # unreachable in this hermetic run.
    one = client.post("/api/operator/gpu/sample",
                      json={"host": "bigbeast", "allow_ssh": True}).json()
    assert one["host"] == "bigbeast" and one["gpus"][0]["mib"] == 40
    both = client.post("/api/operator/gpu/sample").json()
    assert [s["host"] for s in both["samples"]] == ["megabeast", "bigbeast"]
    assert ("preview", "gpu_status_megabeast") not in seen
    assert ("preview", "gpu_status_bigbeast") in seen
    assert ("execute", "gpu_status_bigbeast", True) in seen
    assert client.post("/api/operator/gpu/sample",
                       json={"host": "evil"}).status_code == 400


def test_operator_sample_uses_only_allowlisted_probe(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    seen = []

    def fake_preview(action, **kwargs):
        seen.append(("preview", action))
        return {"action": action, "preview_sha256": "0" * 64}

    def fake_execute(preview, confirm, events_path=None, **kwargs):
        seen.append(("execute", preview["action"], confirm))
        return {"result": "ok", "stdout": "0, 4 MiB, 0 %\n1, 4 MiB, 0 %\n",
                "stderr": ""}

    monkeypatch.setattr(actions, "preview", fake_preview)
    monkeypatch.setattr(actions, "execute", fake_execute)
    # app.py imported the functions directly, so patch those names too.
    monkeypatch.setattr("dashboard.app.do_preview", fake_preview)
    monkeypatch.setattr("dashboard.app.do_execute", fake_execute)
    sample = client.post("/api/operator/gpu/sample",
                         json={"host": "megabeast", "allow_ssh": True}).json()
    assert sample["host"] == "megabeast" and sample["ts"]
    assert seen[0] == ("preview", "gpu_status_megabeast")
    assert seen[1][:2] == ("execute", "gpu_status_megabeast")
    assert actions.COMMANDS["gpu_status_megabeast"][-4:] == [
        "-SshHost", "192.168.55.23", "-SshUser", "muja"]


def test_operator_sample_requires_connection():
    assert client.post("/api/operator/gpu/sample").status_code == 409


AGENT_BODY = {"ts": "2026-12-10T00:00:00+00:00", "hostname": "megabeast",
              "gpus": [{"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32}]}


def agent_up(monkeypatch, body=None):
    monkeypatch.setattr(gpu_telemetry, "fetch_status",
                        lambda host, **kwargs: body or AGENT_BODY)


def agent_down(monkeypatch):
    def no_agent(host, **kwargs):
        raise gpu_telemetry.AgentUnreachable("agent offline")
    monkeypatch.setattr(gpu_telemetry, "fetch_status", no_agent)


def forbid_ssh(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("SSH must not run on this path")
    monkeypatch.setattr("dashboard.app.do_preview", boom)
    monkeypatch.setattr("dashboard.app.do_execute", boom)


def test_operator_sample_http_agent_makes_no_ssh_connection(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    agent_up(monkeypatch)
    forbid_ssh(monkeypatch)
    # Even an explicit allow_ssh request must not spend SSH when HTTP works.
    sample = client.post("/api/operator/gpu/sample",
                         json={"host": "megabeast", "allow_ssh": True}).json()
    assert sample["gpus"][0]["mib"] == 1
    assert operators.history("megabeast")[-1] == sample


def test_operator_sample_automatic_path_never_runs_ssh(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    agent_down(monkeypatch)
    forbid_ssh(monkeypatch)
    body = client.post("/api/operator/gpu/sample",
                       json={"host": "megabeast", "allow_ssh": False}).json()
    assert body["gpus"] == [] and "agent unreachable" in body["error"]
    assert "SSH fallback available" in body["error"]
    assert "retry_at" not in body
    # A failed fallback starts the persisted cooldown; the error then names it.
    operators.record_ssh_attempt("megabeast", False)
    body = client.post("/api/operator/gpu/sample",
                       json={"host": "megabeast"}).json()
    assert body["retry_at"] and "SSH retry at" in body["error"]


def test_operator_sample_explicit_fallback_runs_exactly_one_ssh(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    agent_down(monkeypatch)
    seen = []

    def fake_preview(action, **kwargs):
        seen.append(("preview", action))
        return {"action": action, "preview_sha256": "0" * 64}

    def fake_execute(preview, confirm, events_path=None, **kwargs):
        seen.append(("execute", preview["action"], confirm))
        return {"result": "ok", "stdout": "0, 4 MiB, 0 %\n1, 4 MiB, 0 %\n",
                "stderr": ""}

    monkeypatch.setattr("dashboard.app.do_preview", fake_preview)
    monkeypatch.setattr("dashboard.app.do_execute", fake_execute)
    sample = client.post("/api/operator/gpu/sample",
                         json={"host": "megabeast", "allow_ssh": True}).json()
    assert [g["index"] for g in sample["gpus"]] == [0, 1]
    assert seen == [("preview", "gpu_status_megabeast"),
                    ("execute", "gpu_status_megabeast", True)]
    saved = operators._load_state()["ssh_fallback"]["megabeast"]
    assert saved["failures"] == 0 and saved["last_attempt_ts"]


def test_operator_sample_fallback_is_refused_during_the_cooldown(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    operators.record_ssh_attempt("megabeast", False)
    agent_down(monkeypatch)
    forbid_ssh(monkeypatch)
    body = client.post("/api/operator/gpu/sample",
                       json={"host": "megabeast", "allow_ssh": True}).json()
    assert body["retry_at"] and "SSH retry at" in body["error"]
    assert operators._load_state()["ssh_fallback"]["megabeast"]["failures"] == 1


def test_operator_sample_multi_host_forces_the_http_only_path(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    client.post("/api/operator/hosts/bigbeast/connect")
    agent_down(monkeypatch)
    forbid_ssh(monkeypatch)
    body = client.post("/api/operator/gpu/sample",
                       json={"allow_ssh": True}).json()
    assert [s["host"] for s in body["samples"]] == ["megabeast", "bigbeast"]


def test_http_outcomes_never_touch_the_ssh_fallback_state(monkeypatch):
    client.post("/api/operator/hosts/megabeast/connect")
    state_path = config.OPERATOR_STATE_PATH
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-01-01T00:00:00+00:00")
    before = state_path.read_bytes()
    agent_down(monkeypatch)
    forbid_ssh(monkeypatch)
    client.post("/api/operator/gpu/sample", json={"host": "megabeast"})
    assert state_path.read_bytes() == before
    agent_up(monkeypatch)
    client.post("/api/operator/gpu/sample", json={"host": "megabeast"})
    assert state_path.read_bytes() == before


def test_operator_hosts_api_exposes_probe_retention_and_retry():
    client.post("/api/operator/hosts/megabeast/connect")
    operators.parse_gpu_sample(
        "0, NVIDIA RTX A5000, 20475 MiB, 4 MiB, 0 %, 0 %, 11 W, 36 C\n",
        "megabeast")
    operators.record_ssh_attempt("megabeast", False)
    operators.record_failure("megabeast", "agent unreachable")
    row = next(h for h in client.get("/api/operator/hosts").json()
               if h["id"] == "megabeast")
    assert row["probe_failed"] is True
    assert [g["index"] for g in row["last_measurement"]["gpus"]] == [0]
    assert row["ssh_allowed"] is False and row["ssh_retry_at"]
    assert row["strip"]["state"] == "unreachable"
    assert "last GPU0" in row["strip"]["detail"]


def test_operator_history_is_bounded_and_host_filtered():
    operators.parse_gpu_sample("0, 4 MiB\n1, 4 MiB\n", "bigbeast")
    operators.parse_gpu_sample("0, 4 MiB\n", "megabeast")
    assert len(client.get("/api/operator/gpu/history").json()) == 2
    assert len(client.get("/api/operator/gpu/history",
                          params={"host": "bigbeast"}).json()) == 1
    assert client.get("/api/operator/gpu/history",
                      params={"host": "evil"}).status_code == 400
    assert client.get("/api/operator/gpu/history",
                      params={"limit": 0}).status_code == 422


def test_operator_gpu_select_confirm_flow():
    operators.parse_gpu_sample("0, 22446 MiB, 100 %\n1, 4 MiB, 0 %\n", "bigbeast")
    refused = client.post("/api/operator/gpu/select",
                          json={"host": "bigbeast", "index": 0})
    assert refused.status_code == 409 and "Confirm required" in refused.json()["detail"]
    accepted = client.post("/api/operator/gpu/select",
                           json={"host": "bigbeast", "index": 0, "confirm": True})
    assert accepted.status_code == 200 and accepted.json()["occupied"] is True
    assert client.post("/api/operator/gpu/select",
                       json={"host": "bigbeast", "index": 5}).status_code == 400


def test_operator_job_and_summary_wording():
    job = client.get("/api/operator/job").json()
    assert job["text"] == "Idle — no job running" and job["stats"] is None
    summary = client.get("/api/operator/summary").json()
    assert summary["job"] == job
    assert summary["attention"]["text"].startswith("No host")
    assert len(summary["recent_runs"]) <= 3


def test_operator_summary_adds_the_formatted_overview_without_null_values():
    summary = client.get("/api/operator/summary").json()
    assert set(summary) == {"job", "hosts", "attention", "recent_runs", "overview"}
    view = summary["overview"]
    assert set(view) == {"attention", "job", "runs"}
    assert view["attention"]["tone"] in ("ok", "warning")
    assert view["job"]["state"] == "idle"
    assert isinstance(view["runs"], list)
    text = json.dumps(view)
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text


# --- Compute page view (dashboard.compute) -----------------------------------

def test_operator_compute_view_contract():
    view = client.get("/api/operator/compute").json()
    assert view["range"]["hours"] == 1
    assert view["range"]["label"] == "the last hour"
    assert [option["hours"] for option in view["range"]["options"]] == [1, 6, 24]
    assert [option["active"] for option in view["range"]["options"]] == [
        True, False, False]
    assert [host["name"] for host in view["hosts"]] == ["megabeast", "bigbeast"]
    for host in view["hosts"]:
        assert {"id", "name", "address", "user", "connected", "state_word",
                "state_tone", "age_label", "meta", "connect_label",
                "gpus"} <= set(host)
        assert host["state_word"] in ("Connected", "Not connected")
        assert host["age_label"] == "No sample yet"
        assert host["connect_label"] in ("Connect", "Disconnect")
    assert view["selection"]["selected"] is False
    assert view["selection"]["text"] == "No GPU selected for the next launch."
    assert view["status"]["text"] == "2 hosts · 0 GPUs"
    assert view["history"]["charts"] == []
    assert "No GPU history yet" in view["history"]["empty_text"]


def test_operator_compute_range_is_validated():
    for hours in (1, 6, 24):
        response = client.get("/api/operator/compute", params={"hours": hours})
        assert response.status_code == 200
        assert response.json()["range"]["hours"] == hours
    assert client.get("/api/operator/compute",
                      params={"hours": 2}).status_code == 400
    assert client.get("/api/operator/compute",
                      params={"hours": 0}).status_code == 400


def test_operator_compute_renders_gpu_rows_and_charts_without_internal_values():
    operators.parse_gpu_sample(
        "0, NVIDIA RTX A5000, 24564 MiB, 1 MiB, 0 %, 0 %, 20.47 W, 36 C\n"
        "1, NVIDIA RTX A5000, 24564 MiB, 22446 MiB, 100 %, 95 %, 145.6 W, 71 C\n",
        "bigbeast")
    operators.parse_gpu_sample(
        "0, NVIDIA RTX A5000, 24564 MiB, 1024 MiB, 12 %, 4 %, 55.0 W, 40 C\n"
        "1, NVIDIA RTX A5000, 24564 MiB, 22446 MiB, 100 %, 95 %, 145.6 W, 71 C\n",
        "bigbeast")
    operators.append_event(config.EVENTS_PATH,
                           {"action": "execute", "target": "start_annotate",
                            "result": "ok"})
    view = client.get("/api/operator/compute").json()
    bigbeast = view["hosts"][1]
    assert [gpu["title"] for gpu in bigbeast["gpus"]] == [
        "GPU 0 · RTX A5000", "GPU 1 · RTX A5000"]
    zero, one = bigbeast["gpus"]
    assert zero["vram"]["free_total_label"].endswith("GiB")
    assert zero["vram"]["aria_label"].startswith("VRAM ")
    assert zero["badge"]["word"] in ("FREE", "BUSY")
    assert one["badge"]["word"] == "BUSY"
    assert one["occupied_note"] and "GiB" in one["occupied_note"]
    charts = view["history"]["charts"]
    assert [chart["key"] for chart in charts] == [
        "bigbeast:0", "bigbeast:1"]
    for chart in charts:
        assert chart["placeholder"] is None
        assert chart["vram_points"] and chart["util_points"]
        assert "?" not in chart["label"]
    full = charts[0]
    assert full["full"] is True
    assert full["left_axis"][0]["label"].endswith("GiB")
    assert full["right_axis"][0]["label"] == "100%"
    assert view["history"]["subtitle"] == "the last hour · 1 job event"

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)

    for text in strings(view):
        for banned in ("null", "not_measured", "NaN", "undefined", "MiB"):
            assert banned not in text, (banned, text)


def test_operator_compute_selection_note_follows_the_real_state():
    operators.parse_gpu_sample("0, 4 MiB, 0 %\n1, 4 MiB, 0 %\n", "bigbeast")
    client.post("/api/operator/gpu/select",
                json={"host": "bigbeast", "index": 0})
    note = client.get("/api/operator/compute").json()["selection"]
    assert note["selected"] is True
    assert note["text"] == ("GPU 0 on bigbeast is selected. "
                            "Launch a job from Controls.")
    assert note["note"] is None




# --- Runs page and run report (dashboard.runs) -------------------------------

def _iso(hours_ago):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


def _seed_events(rows):
    path = config.EVENTS_PATH
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _seed_runs():
    return _seed_events([
        {"ts": _iso(3), "action": "execute", "target": "start_annotate", "result": "ok"},
        {"ts": _iso(2.5), "action": "execute", "target": "stop_annotate", "result": "ok"},
        {"ts": _iso(2), "action": "infer", "target": "crop", "status": "ok", "rows": 4,
         "model": "qwen3-vl-verification"},
        {"ts": _iso(1), "action": "export", "status": "ok", "source": "infer",
         "format": "json", "rows": 2, "destination": "reports/exports/infer-x.json"},
    ])


def _newest_run_id():
    return client.get("/api/runs").json()["runs"][0]["id"]


def test_runs_endpoint_teaches_when_empty():
    data = client.get("/api/runs").json()
    assert data["runs"] == [] and data["total"] == 0
    assert data["empty"]["title"] == "No runs recorded yet"
    assert data["filters"]["range"]["value"] == "24h"
    assert data["range_label"] == "Showing the last 24 hours"
    assert data["status_legend"].startswith("Running:")


def test_runs_endpoint_lists_derived_runs_and_narrows_filters():
    _seed_runs()
    data = client.get("/api/runs").json()
    assert [row["workflow"] for row in data["runs"]] == [
        "export", "inference", "annotation"]
    assert all(row["id"] for row in data["runs"])
    assert data["runs"][-1]["status_label"] == "Succeeded"
    assert data["runs"][-1]["duration_label"] == "30 min"
    assert data["runs"][-1]["name"].startswith("Annotation run · ")
    assert data["count_label"] == "3 runs"
    only = client.get("/api/runs", params={"workflow": "inference"}).json()
    assert [row["workflow"] for row in only["runs"]] == ["inference"]
    assert client.get("/api/runs", params={"range": "2h"}).status_code == 400
    assert client.get("/api/runs", params={"workflow": "nope"}).status_code == 400
    assert client.get("/api/runs", params={"status": "weird"}).status_code == 400


def test_runs_search_matches_id_and_artifact_path():
    _seed_runs()
    by_path = client.get("/api/runs", params={"q": "infer-x"}).json()
    assert [row["workflow"] for row in by_path["runs"]] == ["export"]
    run_id = _newest_run_id()
    by_id = client.get("/api/runs", params={"q": run_id}).json()
    assert [row["id"] for row in by_id["runs"]] == [run_id]


def test_run_report_endpoint_has_every_section_and_404s_unknown():
    _seed_runs()
    run_id = client.get("/api/runs").json()["runs"][-1]["id"]
    report = client.get(f"/api/runs/{run_id}").json()
    assert report["run"]["id"] == run_id
    assert report["run"]["name"].startswith("Annotation run · ")
    assert report["run"]["status_label"] == "Succeeded"
    assert report["run"]["facts"]
    assert report["metrics"]["rows"]
    assert report["charts"]
    assert report["artifacts"][0]["kind"] == "log"
    assert report["log"]["rows"]
    assert report["export"]["options"]["filter_value"] == run_id
    assert client.get("/api/runs/AN-1970-01-01-0000").status_code == 404


def test_run_artifacts_are_downloadable_and_contained(monkeypatch, tmp_path):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    inside = allowed / "out.jsonl"
    inside.write_text("hello\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8")
    monkeypatch.setattr(runs.settings, "ALLOWED_ROOTS", (allowed,))
    _seed_events([{"ts": _iso(1), "action": "workflow_execute", "target": "propose",
                   "result": "ok",
                   "argv": ["python", "propose.py", "--out", str(inside),
                            "--output", str(outside)]}])
    run_id = _newest_run_id()
    log = client.get(f"/api/runs/{run_id}/artifacts/log")
    assert log.status_code == 200
    assert json.loads(log.text.splitlines()[0])["target"] == "propose"
    output = client.get(f"/api/runs/{run_id}/artifacts/output-0")
    assert output.status_code == 200 and output.text.strip() == "hello"
    # The second named path exists but is outside the allowlisted roots.
    assert client.get(f"/api/runs/{run_id}/artifacts/output-1").status_code == 404
    assert client.get(f"/api/runs/{run_id}/artifacts/output-9").status_code == 404
    assert client.get("/api/runs/AN-1970-01-01-0000/artifacts/log").status_code == 404


def test_run_export_source_previews_and_writes(monkeypatch, tmp_path):
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    _seed_runs()
    run_id = _newest_run_id()
    options = {"source": "run", "filter_field": "run_id", "filter_value": run_id,
               "format": "json"}
    preview = client.post("/api/export/preview", json=options)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["row_count"] == 1
    assert body["columns"] == list(runs.EXPORT_COLUMNS)
    assert body["destination"].endswith(".json")
    written = client.post("/api/export", json=dict(options, sha256=body["sha256"],
                                                  confirm=True))
    assert written.status_code == 200, written.text
    assert written.json()["row_count"] == 1
    assert Path(written.json()["destination"]).is_file()


def test_run_export_refuses_an_unknown_run(monkeypatch, tmp_path):
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    response = client.post("/api/export/preview",
                           json={"source": "run", "filter_field": "run_id",
                                 "filter_value": "AN-1970-01-01-0000",
                                 "format": "json"})
    assert response.status_code == 400
    refused = client.post("/api/export/preview",
                          json={"source": "run", "format": "json"})
    assert refused.status_code == 400

def test_progress_runs_endpoint_carries_the_live_now_block(monkeypatch):
    now = state.now()
    monkeypatch.setattr(classifier, "run_attempts", lambda *a, **k: [
        {"class": "excavator", "run_id": "r-live", "mtime": 0,
         "progress": {"class": "excavator", "run_id": "r-live", "status": "running",
                      "started_at": now, "updated_at": now,
                      "current_epoch": 2, "epochs_total": 8,
                      "seeds_completed": 1, "seeds_total": 3,
                      "current_model": "siglip2_b16", "stage": "train"},
         "hardware": [], "sampler": None, "release": None}])
    data = client.get("/api/progress/runs").json()
    assert data["now"]["state"] == "active"
    card = data["now"]["cards"][0]
    for key in ("entry_id", "task_text", "model_text", "status", "bar",
                "elapsed_text", "eta_text"):
        assert card.get(key), key
    # The done text is the bar's own text; the card does not repeat it.
    assert "done_text" not in card and card["bar"]["text"]
    assert card["bar"]["percent"] == 42  # (1 seed * 8 + 2) / (3 * 8)
    text = json.dumps(data)
    for banned in ("not_measured", "NaN", "undefined"):
        assert banned not in text, banned


def test_progress_runs_endpoint_survives_a_half_written_progress_file(monkeypatch):
    monkeypatch.setattr(classifier, "run_attempts", lambda *a, **k: [
        {"class": "excavator", "run_id": "r-half", "mtime": 0,
         "progress": {"status": "failed", "malformed": True,
                      "errors": ["malformed or still being written"]},
         "hardware": [], "sampler": None, "release": None}])
    response = client.get("/api/progress/runs")
    assert response.status_code == 200
    entry = next(entry for entry in response.json()["entries"]
                 if entry["id"] == "classifier:excavator:r-half")
    assert entry["status"]["word"] == "Unknown"
    assert "malformed or still being written" in entry["state_detail"]
