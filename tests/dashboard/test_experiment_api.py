"""Experiment API router: containment probes, endpoints and schemas (Task 6.3).

Written first (TDD RED): ``dashboard.experiment_api`` does not exist yet.

Containment probes come first, per the plan: an invalid ``run_id`` is refused
with 400 by the allowlist, and a ``frame`` that is not one of the run's
manifest frames - or not in ``frame_index.json`` - is 404. The handler never
joins user input onto a path: ``frame`` is only ever a lookup key.

Every fixture is a fabricated run directory in ``tmp_path`` (the layout of
``scripts/annotation/experiment/record.py``) plus a fake frame index and gold
references; no real run or dataset is read or touched.
"""

import asyncio
import io
import json
import os
import re
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dashboard import experiment_api
from dashboard.app import app

client = TestClient(app)

RUN_ID = "20261209T140322Z__A3__pilot__ab12cd"
FRAME = "20260907_010840__3391786.jpg"
FRAME_2 = "20260907_010940__3391798.jpg"
OTHER_FRAME = "20260907_011040__3391810.jpg"  # indexed, but not a run frame

IMAGE_SIZE = (320, 240)


class FakeProbe:
    """SystemProbe-shaped fake: no hardware is touched by the API tests."""

    def snapshot(self):
        return {
            "gpu": {"util_pct": 87, "mem_used_mb": 15234.0,
                    "mem_total_mb": 24564.0, "temp_c": 71, "power_w": 220.4},
            "ram": {"used_mb": 18234.0, "total_mb": 32768.0},
            "cpu_pct": 35.2,
        }


def _run_meta(run_id=RUN_ID, **overrides):
    meta = {
        "schema": 1,
        "run_id": run_id,
        "arm": "A3",
        "config_sha256": "a" * 64,
        "git_sha": "b" * 40,
        "split": "pilot",
        "frames": [FRAME, FRAME_2],
        "benchmark_lock_sha256": "c" * 64,
        "services": {"detector": "yolo11l@9090"},
        "started_at": "2026-12-09T14:03:22Z",
        "host": "ws-01",
    }
    meta.update(overrides)
    return meta


def _stats(seq, **overrides):
    row = {
        "seq": seq,
        "ts": "2026-12-09T14:03:22Z",
        "mono_s": 1234.5,
        "frame_idx": seq,
        "frames_total": 2,
        "stage": "verify",
        "gpu": {"util_pct": 87, "mem_used_mb": 15234,
                "mem_total_mb": 24564, "temp_c": 71, "power_w": 220.4},
        "cpu_pct": 35.2,
        "ram_used_mb": 18234,
        "ram_total_mb": 32768,
        "elapsed_s": 1234.5,
        "eta_s": 2100,
    }
    row.update(overrides)
    return row


def _event(seq, **overrides):
    row = {"seq": seq, "ts": "2026-12-09T14:03:22Z", "level": "info",
           "stage": None, "message": f"event {seq}"}
    row.update(overrides)
    return row


def _prediction(frame, **overrides):
    record = {
        "frame": frame,
        "arm": "A3",
        "seed": 0,
        "boxes": [{"class": "person", "box_xyxy": [1.0, 2.0, 30.0, 30.0],
                   "score": 0.91, "sources": ["detect"]}],
        "timing_ms": {"detect": 410, "total": 413},
        "stages": {"detect": {"candidates": 1}},
    }
    record.update(overrides)
    return record


def _summary(run_id=RUN_ID, **overrides):
    payload = {
        "schema": 1,
        "run_id": run_id,
        "frames_total": 2,
        "frames_done": 2,
        "gpu_s_total": 123.4,
        "wall_s_total": 456.7,
        "peak_vram_mb": 15234,
        "stage_ms": {"tile": 240, "detect": 8200, "fuse": 60},
        "per_class": {"person": {"candidates": 14, "accepted": 8}},
        "exit_status": "ok",
        "exit_code": 0,
    }
    payload.update(overrides)
    return payload


def _results(run_id=RUN_ID, **overrides):
    payload = {
        "schema": 1,
        "run_id": run_id,
        "arm": "A3",
        "split": "pilot",
        "iou_threshold": 0.5,
        "classes": ["mixer", "person", "telehandler"],
        "per_class": {
            "person": {"precision": 0.9, "recall": 0.8, "f1": 0.85, "tp": 8,
                       "fp": 1, "fn": 2, "mean_iou": 0.7,
                       "ci": {"f1": {"interval": [0.7, 0.9], "draws_kept": 1000}}},
        },
        "micro": {"precision": 0.88, "recall": 0.8, "f1": 0.84,
                  "ci": {"f1": {"interval": [0.72, 0.91], "draws_kept": 1000}}},
        "mean_iou": 0.71,
        "tightness": {"median": 1.02, "p90": 1.3, "in_range_share": 0.93,
                      "range": [0.7, 1.4]},
        "cost": {"gpu_s_per_frame": 61.7, "wall_s_per_frame": 228.35,
                 "peak_vram_mb": 15234, "usd_per_1k_frames": None,
                 "usd_rate_per_gpu_hour": None},
        "bars": {"B1": {"pass": True}, "B2": {"pass": True},
                 "B3": {"pass": True}, "B5": {"pass": False}},
        "inputs": {},
    }
    payload.update(overrides)
    return payload


def _append(path, *lines):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for line in lines:
            handle.write(line)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Point every router setting at tmp_path and inject a fake hardware probe."""
    root = tmp_path / "experiments"
    gold = tmp_path / "gold_set"
    gold.mkdir()
    monkeypatch.setattr(experiment_api, "OUT_ROOT", root)
    monkeypatch.setattr(experiment_api, "FRAME_INDEX_PATH",
                        gold / "frame_index.json")
    monkeypatch.setattr(experiment_api, "GOLD_REFERENCES_PATH",
                        gold / "gold_references.json")
    monkeypatch.setattr(experiment_api, "GOLD_ANNOTATION_PATH",
                        gold / "gold_annotation.json")
    monkeypatch.setattr(experiment_api, "GOLD_MANIFEST_PATH",
                        gold / "gold_manifest.json")
    monkeypatch.setattr(experiment_api, "PROBE", FakeProbe())
    return SimpleNamespace(root=root, gold=gold)


@pytest.fixture
def make_run(isolated):
    """Fabricate one run directory (finished by default) plus its inputs."""

    def _make(*, run_id=RUN_ID, summary=True, meta=None):
        run_dir = isolated.root / run_id
        run_dir.mkdir(parents=True)
        (run_dir / "run.json").write_text(
            json.dumps(_run_meta(run_id, **(meta or {}))), encoding="utf-8")
        (run_dir / "stats.jsonl").touch()
        (run_dir / "events.jsonl").touch()
        _append(run_dir / "stats.jsonl",
                *[json.dumps(_stats(seq)) + "\n" for seq in (1, 2, 3)])
        _append(run_dir / "events.jsonl",
                *[json.dumps(_event(seq)) + "\n" for seq in (0, 1)])
        _append(run_dir / "predictions.jsonl",
                json.dumps(_prediction(FRAME)) + "\n",
                json.dumps(_prediction(FRAME_2)) + "\n")
        if summary:
            (run_dir / "summary.json").write_text(
                json.dumps(_summary(run_id)), encoding="utf-8")
            (run_dir / "results.json").write_text(
                json.dumps(_results(run_id)), encoding="utf-8")

        image = isolated.gold / "frame.png"
        if not image.exists():
            Image.new("RGB", IMAGE_SIZE, "white").save(image)
        (isolated.gold / "frame_index.json").write_text(json.dumps({
            "schema": 1,
            "frames": {FRAME: str(image), FRAME_2: str(image),
                       OTHER_FRAME: str(image)},
        }), encoding="utf-8")
        (isolated.gold / "gold_references.json").write_text(json.dumps({
            "person": {FRAME: [{"box_xyxy": [2, 3, 30, 40], "status": "good",
                                "drawn": True}]},
            "telehandler": {FRAME: [{"box_xyxy": [5, 5, 20, 20],
                                     "status": "good", "drawn": True}]},
            "mixer": {},
        }), encoding="utf-8")
        (isolated.gold / "gold_annotation.json").write_text(json.dumps({
            "schema": 1,
            "references": {
                "person": {FRAME: [{"box_xyxy": [2, 3, 30, 40],
                                    "status": "good", "drawn": True}]},
                "telehandler": {FRAME: [{"box_xyxy": [5, 5, 20, 20],
                                         "status": "good", "drawn": True}]},
                "mixer": {},
            },
        }), encoding="utf-8")
        (isolated.gold / "gold_manifest.json").write_text(json.dumps({
            "schema_version": 1,
            "frames": [{"image": FRAME,
                        "states": {"person": "present",
                                   "telehandler": "present",
                                   "mixer": "unannotated"}},
                       {"image": FRAME_2,
                        "states": {"person": "present",
                                   "telehandler": "verified absent",
                                   "mixer": "unannotated"}}],
        }), encoding="utf-8")
        return SimpleNamespace(run_dir=run_dir, gold=isolated.gold,
                               root=isolated.root)

    return _make


@pytest.fixture
def run(make_run):
    return make_run()


# --- Containment probes (written before the handler) ------------------------

def test_run_id_allowlist_rejects_traversal(run):
    """run_id '../../etc' never reaches the filesystem: 400 from the allowlist."""
    response = client.get("/api/experiment/runs/..%2F..%2Fetc")
    assert response.status_code == 400
    assert "run_id" in response.json()["detail"]


def test_run_id_allowlist_rejects_windows_traversal(run):
    """The Windows separator is a real traversal too: also 400, not a read."""
    response = client.get("/api/experiment/runs/..%5C..%5Cetc/stats")
    assert response.status_code == 400


def test_run_id_resolver_refuses_traversal_before_touching_disk(run):
    """The allowlist is the resolver's own guard, independent of routing."""
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as caught:
        experiment_api._run_dir("../../etc")
    assert caught.value.status_code == 400


def test_frame_resolver_never_joins_user_input(run):
    """The frame resolver treats its input as a key, never as a path."""
    from fastapi import HTTPException

    for frame in ("../../secret.jpg", "..\\..\\secret.jpg",
                  "20260907_010840__3391786.jpg.extra"):
        with pytest.raises(HTTPException) as caught:
            experiment_api._frame_path(frame, {"frames": [FRAME]})
        assert caught.value.status_code == 404


def test_frame_traversal_is_not_found(run):
    """frame '..%2F..%2Fsecret.jpg' is never joined onto a path: 404."""
    secret = run.gold.parent / "secret.jpg"
    secret.write_bytes(b"not an image, and never served")
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/..%2F..%2Fsecret.jpg")
    assert response.status_code == 404
    assert b"not an image" not in response.content


def test_frame_traversal_with_a_backslash_is_not_found(run):
    """The Windows traversal reaches the handler and dies at the manifest check."""
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/..%5C..%5Csecret.jpg")
    assert response.status_code == 404


def test_frame_outside_the_run_manifest_is_not_found(run):
    """OTHER_FRAME is in frame_index.json but not in this run's run.json."""
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{OTHER_FRAME}")
    assert response.status_code == 404


def test_frame_missing_from_the_index_is_not_found(run):
    """Even a manifest frame is only served when frame_index.json resolves it."""
    index = json.loads((run.gold / "frame_index.json").read_text())
    del index["frames"][FRAME_2]
    (run.gold / "frame_index.json").write_text(json.dumps(index))
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME_2}")
    assert response.status_code == 404


def test_unknown_run_is_not_found(run):
    assert client.get("/api/experiment/runs/no-such-run").status_code == 404
    assert client.get(
        "/api/experiment/runs/no-such-run/stats").status_code == 404
    assert client.get(
        "/api/experiment/runs/no-such-run/stream").status_code == 404
    assert client.get(
        "/api/experiment/runs/no-such-run/preview/anything.jpg").status_code == 404


# --- The seven experiment endpoints -----------------------------------------

def test_runs_lists_rows_with_the_plan_schema(run):
    response = client.get("/api/experiment/runs")
    assert response.status_code == 200
    [row] = response.json()
    # The plan's schema plus the additive fields (started_at/exit_code and the
    # preformatted display block); nothing documented was removed or renamed.
    assert {"run_id", "arm", "split", "status", "frames_done", "frames_total",
            "elapsed_s", "eta_s", "stage"} <= set(row)
    assert row["run_id"] == RUN_ID
    assert row["arm"] == "A3"
    assert row["split"] == "pilot"
    assert row["status"] == "done"
    assert row["frames_done"] == row["frames_total"] == 2


def test_runs_rows_carry_display_strings(run):
    """Every displayed number is preformatted by the API (plan 7.4)."""
    [row] = client.get("/api/experiment/runs").json()
    display = row["display"]
    assert display["frames"] == "2/2"
    assert display["progress_pct"] == "100.0%"
    # The finished run's elapsed is the summary wall time: 456.7 s.
    assert display["elapsed"] == "00:07:36"
    # GPU time is not printed on the row (it was always 00:00:00); the raw
    # gpu_s_total stays in the payload.
    assert "gpu_time" not in display
    assert row["gpu_s_total"] == 123.4
    assert display["eta"] == "—"
    assert display["stage"] == "—"
    assert display["exit_code"] == "0"


def test_display_never_leaks_nan_or_none():
    """Malformed rows degrade to an em dash, never "nan%", "None" or a raise."""
    display = experiment_api._stats_display({
        "seq": 1,
        "gpu": {"util_pct": float("nan"), "mem_used_mb": None,
                "mem_total_mb": -1, "temp_c": 71, "power_w": -5},
        "cpu_pct": None, "ram_used_mb": "x", "elapsed_s": None,
        "eta_s": -10})
    text = json.dumps(display)
    assert "nan" not in text.lower() and "None" not in text
    assert display["gpu"]["util"] == "—"
    assert display["gpu"]["vram"] == "— / —"
    assert display["gpu"]["power"] == "—"
    assert display["gpu"]["temp"] == "71 °C"  # negative temperatures are real
    assert display["elapsed"] == "—"
    assert display["eta"] == "—"


def test_negative_summary_values_do_not_500_the_run_list(make_run):
    """A corrupt summary must not break every row of the P1 table."""
    fixture = make_run()
    (fixture.run_dir / "summary.json").write_text(json.dumps(_summary(
        gpu_s_total=-1, wall_s_total=-2, peak_vram_mb=-3)), encoding="utf-8")

    response = client.get("/api/experiment/runs")

    assert response.status_code == 200
    [row] = response.json()
    assert "gpu_time" not in row["display"]
    assert row["display"]["elapsed"] == "—"
    assert row["gpu_s_total"] == -1  # the raw value is unchanged


def test_negative_stats_values_do_not_break_the_stream(run):
    """The SSE drain formats every row; a corrupt one must not raise."""
    _append(run.run_dir / "stats.jsonl", json.dumps(_stats(
        4, gpu={"util_pct": -1, "mem_used_mb": -2, "mem_total_mb": -3,
                "temp_c": -4, "power_w": -5},
        cpu_pct=-6, ram_used_mb=-7, ram_total_mb=-8, elapsed_s=-9)) + "\n")
    with client.stream(
            "GET", f"/api/experiment/runs/{RUN_ID}/stream") as response:
        payloads = [json.loads(line[len("data:"):].strip())
                    for line in response.iter_lines() if line.startswith("data:")]
    last = [payload for payload in payloads if payload["type"] == "stats"][-1]
    assert last["display"]["gpu"]["util"] == "—"
    assert last["display"]["gpu"]["temp"] == "-4 °C"
    assert last["display"]["elapsed"] == "—"


def test_run_detail_returns_run_json_summary_and_gated_live_fields(run):
    response = client.get(f"/api/experiment/runs/{RUN_ID}")
    assert response.status_code == 200
    body = response.json()
    assert body["run_id"] == RUN_ID
    assert body["status"] == "done"
    assert body["run"]["run_id"] == RUN_ID
    assert body["run"]["arm"] == "A3"
    assert body["summary"]["exit_status"] == "ok"
    # A finished run carries no machine telemetry: the sample, the hardware
    # probe and the live header fields are gone (design 5.4).
    assert body["last_stats"] is None
    assert body["display"]["hardware"] is None
    for key in ("eta", "stage", "progress_pct"):
        assert key not in body["display"], key


def test_run_detail_keeps_live_fields_while_running(make_run):
    make_run(summary=False)
    body = client.get(f"/api/experiment/runs/{RUN_ID}").json()
    assert body["status"] == "running"
    assert body["last_stats"]["seq"] == 3
    display = body["display"]
    assert display["hardware"]["gpu"]["util"] == "87.0%"
    assert display["eta"] == "00:35:00"
    assert display["stage"] == "verify"
    assert display["progress_pct"] == "100.0%"


def test_run_detail_started_at_is_the_local_label(run):
    from dashboard import experiment_view

    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    assert display["started_at"] == experiment_view.time_label(
        "2026-12-09T14:03:22Z")
    assert display["started_at"] != "2026-12-09T14:03:22Z"


def test_run_detail_carries_the_scored_line_and_details(run):
    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    scored = display["scored"]
    assert scored["recorded"] is True
    assert scored["line"] == "Micro-F1 84.0% · mIoU 71.0% · tightness 1.02"
    assert any(line.startswith("Micro-F1") for line in scored["lines"])
    assert any(line.startswith("Person:") for line in scored["lines"])


def test_run_detail_without_results_is_not_scored(make_run):
    make_run(summary=False)
    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    assert display["scored"]["recorded"] is False
    assert display["scored"]["line"] == "Not scored yet"
    assert display["scored"]["lines"] == []


def test_run_detail_carries_the_last_error_event(run):
    _append(run.run_dir / "events.jsonl",
            json.dumps(_event(2, level="warning", message="a warning")) + "\n",
            json.dumps(_event(3, level="error", stage="verify",
                              message="vlm request failed\ntraceback here")) + "\n",
            json.dumps(_event(4, message="recovered")) + "\n")
    body = client.get(f"/api/experiment/runs/{RUN_ID}").json()
    assert body["last_error"]["message"] == "vlm request failed\ntraceback here"
    assert body["last_error"]["stage"] == "verify"
    assert body["last_error"]["ts"] == "2026-12-09T14:03:22Z"


def test_run_detail_without_errors_has_no_last_error(run):
    assert client.get(f"/api/experiment/runs/{RUN_ID}").json()["last_error"] is None


def test_run_detail_display_has_units_for_every_hardware_card(make_run):
    """P2 cards print API strings: % for util/cpu, GB for VRAM/RAM, °C for temp."""
    make_run(summary=False)
    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    hardware = display["hardware"]
    assert hardware["gpu"]["util"] == "87.0%"
    assert hardware["gpu"]["temp"] == "71 °C"
    assert hardware["gpu"]["temp_level"] == "warning"
    assert hardware["gpu"]["power"] == "220 W"
    # 15234 MiB / 24564 MiB -> 14.9 GiB / 24.0 GiB
    assert hardware["gpu"]["vram"] == "14.9 GB / 24.0 GB"
    assert hardware["gpu"]["vram_fill"] == "62.0%"
    assert hardware["ram"]["text"] == "17.8 GB / 32.0 GB"
    assert hardware["cpu"]["text"] == "35.2%"


def test_run_detail_display_summarises_the_finished_run(run):
    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    assert display["config_sha"] == "a" * 8
    assert display["git_sha"] == "b" * 8
    assert display["frames"] == "2/2"
    assert display["elapsed"] == "00:07:36"
    assert display["exit_code"] == "0"
    assert display["score_counts"]["text"] == "TP 8 · FP 1 · FN 2"
    assert display["summary"]["gpu_time"] == "00:02:03"
    assert display["summary"]["wall_time"] == "00:07:36"
    assert display["summary"]["peak_vram"] == "14.9 GB"
    # The last frame's per-stage counts come from predictions.jsonl (the
    # fixture writes one line per manifest frame, so FRAME_2 is the last).
    assert display["last_prediction"] == {
        "frame": FRAME_2,
        "stages": [{"stage": "detect", "in": "—", "out": "1",
                    "detail": "—", "ms": "410 ms"}],
    }
    by_stage = {row["stage"]: row for row in display["summary"]["stages"]}
    assert by_stage["detect"]["per_frame"] == "4100.0 ms/frame"
    assert display["summary"]["per_class"] == [
        {"class": "person", "candidates": "14", "accepted": "8"}]


def test_run_detail_summary_omits_unmeasured_totals(make_run):
    """A zero GPU time or peak VRAM is not a measurement: print nothing."""
    fixture = make_run()
    (fixture.run_dir / "summary.json").write_text(json.dumps(_summary(
        gpu_s_total=0.0, peak_vram_mb=0.0)), encoding="utf-8")
    summary = client.get(
        f"/api/experiment/runs/{RUN_ID}").json()["display"]["summary"]
    assert summary["gpu_time"] == ""
    assert summary["peak_vram"] == ""
    assert summary["wall_time"] == "00:07:36"


def test_run_detail_display_probe_failure_is_unavailable_not_500(make_run,
                                                               monkeypatch):
    make_run(summary=False)

    class Broken:
        def snapshot(self):
            raise RuntimeError("no psutil")

    monkeypatch.setattr(experiment_api, "PROBE", Broken())
    response = client.get(f"/api/experiment/runs/{RUN_ID}")
    assert response.status_code == 200
    assert response.json()["display"]["hardware"]["gpu"] is None


def test_run_detail_reads_only_a_bounded_stats_tail(make_run, monkeypatch):
    """The detail's last row comes from the store's bounded tail read."""
    make_run(summary=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("detail must not re-read the whole stats file")

    monkeypatch.setattr(experiment_api.experiment_store, "read_stats_since",
                        forbidden)
    body = client.get(f"/api/experiment/runs/{RUN_ID}").json()
    assert body["last_stats"]["seq"] == 3


def test_stats_returns_rows_after_since(run):
    response = client.get(f"/api/experiment/runs/{RUN_ID}/stats?since=1")
    assert response.status_code == 200
    assert [row["seq"] for row in response.json()] == [2, 3]


def test_stats_defaults_to_every_row(run):
    assert [row["seq"] for row in
            client.get(f"/api/experiment/runs/{RUN_ID}/stats").json()] == [1, 2, 3]


def test_stats_since_beyond_the_last_seq_is_empty(run):
    response = client.get(f"/api/experiment/runs/{RUN_ID}/stats?since=999")
    assert response.status_code == 200
    assert response.json() == []


def test_stats_tailer_returns_only_new_rows_across_polls(run):
    """The router keeps one StatsTailer per run: a poll advances its offset."""
    stats_path = run.run_dir / "stats.jsonl"
    assert client.get(
        f"/api/experiment/runs/{RUN_ID}/stats?since=3").json() == []
    _append(stats_path, json.dumps(_stats(4)) + "\n")
    assert [row["seq"] for row in client.get(
        f"/api/experiment/runs/{RUN_ID}/stats?since=3").json()] == [4]


def test_alternating_since_does_not_reset_the_shared_tailer(run):
    """A behind-caller read is one-shot; the shared tailer keeps its offset."""
    url = f"/api/experiment/runs/{RUN_ID}/stats"
    assert client.get(url + "?since=3").json() == []
    key = str(experiment_api._run_dir(RUN_ID))
    tailer = experiment_api._POLLERS[key].tailer
    offset = tailer.offset
    assert offset > 0

    assert [row["seq"] for row in client.get(url + "?since=0").json()] == [1, 2, 3]
    assert client.get(url + "?since=99").json() == []
    assert client.get(url + "?since=98").json() == []

    assert experiment_api._POLLERS[key].tailer is tailer
    assert tailer.offset == offset
    _append(run.run_dir / "stats.jsonl", json.dumps(_stats(4)) + "\n")
    assert [row["seq"] for row in client.get(url + "?since=3").json()] == [4]


def test_concurrent_polls_do_not_reset_the_shared_tailer(run):
    """A behind-caller poll running beside a current one never replaces it."""
    _append(run.run_dir / "stats.jsonl", json.dumps(_stats(4)) + "\n")
    run_dir = experiment_api._run_dir(RUN_ID)
    assert [row["seq"] for row in experiment_api._stats_since(run_dir, 3)] == [4]
    key = str(run_dir)
    tailer = experiment_api._POLLERS[key].tailer
    offset = tailer.offset
    barrier = threading.Barrier(2)
    results = {}

    def poll(since):
        barrier.wait()
        results[since] = experiment_api._stats_since(run_dir, since)

    threads = [threading.Thread(target=poll, args=(since,))
               for since in (4, 0)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert experiment_api._POLLERS[key].tailer is tailer
    assert tailer.offset == offset
    assert all(row["seq"] > since for since, rows in results.items()
               for row in rows)


def test_events_since_and_default(run):
    url = f"/api/experiment/runs/{RUN_ID}/events"
    # events seq starts at 0, so the default must be -1, not 0.
    assert [row["seq"] for row in client.get(url).json()] == [0, 1]
    assert [row["seq"] for row in client.get(url + "?since=0").json()] == [1]
    assert client.get(url + "?since=99").json() == []


def test_stream_yields_data_events_and_closes_on_a_finished_run(run):
    with client.stream(
            "GET", f"/api/experiment/runs/{RUN_ID}/stream") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = [line for line in response.iter_lines()
                 if line.startswith("data:")]
    assert lines, "the SSE stream yielded no data: event"
    payloads = [json.loads(line[len("data:"):].strip()) for line in lines]
    assert {"stats", "event"} <= {payload["type"] for payload in payloads}
    assert any(payload["row"]["seq"] == 0
               for payload in payloads if payload["type"] == "event")
    stats_payloads = [payload for payload in payloads
                      if payload["type"] == "stats"]
    assert stats_payloads and all("display" in payload
                                  for payload in stats_payloads)
    assert stats_payloads[-1]["display"]["gpu"]["util"] == "87.0%"
    assert payloads[-1] == {"type": "done"}


def test_stream_keeps_polling_a_running_run_then_ends_with_done(make_run):
    """A live run keeps the stream open; appended rows arrive, then done."""
    fixture = make_run(summary=False)
    run_dir = fixture.run_dir

    def writer():
        time.sleep(0.3)
        _append(run_dir / "stats.jsonl", json.dumps(_stats(4)) + "\n")
        time.sleep(0.3)
        (run_dir / "summary.json").write_text(json.dumps(_summary()))

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        with client.stream(
                "GET", f"/api/experiment/runs/{RUN_ID}/stream") as response:
            lines = [line for line in response.iter_lines()
                     if line.startswith("data:")]
    finally:
        thread.join()
    payloads = [json.loads(line[len("data:"):].strip()) for line in lines]
    seqs = [payload["row"]["seq"] for payload in payloads
            if payload["type"] == "stats"]
    assert 1 in seqs and 4 in seqs
    assert payloads[-1] == {"type": "done"}


def test_sse_reads_tailers_off_the_event_loop(run, monkeypatch):
    """Blocking JSONL reads happen in a worker thread, not on the loop."""
    on_loop = []

    class Tailer:
        def read(self):
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                on_loop.append(False)
            else:
                on_loop.append(True)
            return []

    monkeypatch.setattr(
        experiment_api, "_stream_tailers",
        lambda run_dir: (Tailer(), Tailer()))
    with client.stream(
            "GET", f"/api/experiment/runs/{RUN_ID}/stream") as response:
        list(response.iter_lines())
    assert on_loop and not any(on_loop)


def test_preview_returns_a_png_overlay(run):
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert Image.open(io.BytesIO(response.content)).size == IMAGE_SIZE


def test_preview_draws_the_boxes(run):
    """Predicted boxes are solid class colour, gold boxes dashed, on the canvas."""
    predictions = [{"frame": FRAME, "arm": "A3", "seed": 0,
                    "boxes": [{"class": "person",
                               "box_xyxy": [150, 100, 200, 160],
                               "score": 0.9, "sources": ["detect"]}],
                    "timing_ms": {}, "stages": {}}]
    (run.run_dir / "predictions.jsonl").write_text(
        json.dumps(predictions[0]) + "\n", encoding="utf-8")
    references = {"person": {}, "mixer": {},
                  "telehandler": {FRAME: [
                      {"box_xyxy": [160, 120, 220, 180],
                       "status": "good", "drawn": True}]}}
    (run.gold / "gold_references.json").write_text(json.dumps(references))

    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}")

    assert response.status_code == 200
    image = Image.open(io.BytesIO(response.content)).convert("RGB")
    assert image.getpixel((152, 100)) == experiment_api.CLASS_COLORS["person"]
    assert image.getpixel((162, 120)) == experiment_api.CLASS_COLORS["telehandler"]


def test_preview_is_downscaled_to_a_bounded_size(run):
    big = run.gold / "big.png"
    Image.new("RGB", (3200, 1200), "white").save(big)
    index = json.loads((run.gold / "frame_index.json").read_text())
    index["frames"][FRAME] = str(big)
    (run.gold / "frame_index.json").write_text(json.dumps(index))

    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}")

    assert response.status_code == 200
    image = Image.open(io.BytesIO(response.content))
    assert max(image.size) == experiment_api.PREVIEW_MAX_SIDE
    assert image.size == (experiment_api.PREVIEW_MAX_SIDE,
                          experiment_api.PREVIEW_MAX_SIDE * 1200 // 3200)


def test_preview_is_cached_until_the_frame_changes(run, monkeypatch):
    calls = []
    real = experiment_api._render_preview

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(experiment_api, "_render_preview", counting)
    url = f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}"
    assert client.get(url).status_code == 200
    assert client.get(url).status_code == 200
    assert len(calls) == 1
    image = run.gold / "frame.png"
    stat = image.stat()
    os.utime(image, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert client.get(url).status_code == 200
    assert len(calls) == 2


def test_preview_decompression_bomb_is_a_clean_http_error(run, monkeypatch):
    def bomb(*args, **kwargs):
        raise Image.DecompressionBombError("too many pixels")

    monkeypatch.setattr(experiment_api.Image, "open", bomb)
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}")
    assert response.status_code == 413
    assert "large" in response.json()["detail"]


# --- Full detail: the recorded frame itself ---------------------------------


def test_full_detail_serves_the_recorded_frame_unmodified(run):
    image = run.gold / "frame.png"
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}?plain=1&full=1")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    # Byte for byte: no downscale, no re-encode, no cache copy.
    assert response.content == image.read_bytes()
    assert response.headers["content-length"] == str(image.stat().st_size)


def test_full_detail_media_type_follows_the_frame_file(run):
    jpeg = run.gold / "frame.jpg"
    Image.new("RGB", IMAGE_SIZE, "white").save(jpeg, format="JPEG")
    index = json.loads((run.gold / "frame_index.json").read_text())
    index["frames"][FRAME] = str(jpeg)
    (run.gold / "frame_index.json").write_text(json.dumps(index))

    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}?plain=1&full=1")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == jpeg.read_bytes()


def test_full_detail_requires_plain(run):
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}?full=1")
    assert response.status_code == 400
    assert "plain=1" in response.json()["detail"]


def test_full_detail_refuses_max(run):
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}?plain=1&full=1&max=320")
    assert response.status_code == 400
    assert "max" in response.json()["detail"]


def test_full_detail_unknown_frame_is_not_found(run):
    assert client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{OTHER_FRAME}?plain=1&full=1"
    ).status_code == 404


def test_image_media_type_reads_the_suffix():
    assert experiment_api._image_media_type(
        experiment_api.Path("a.JPG")) == "image/jpeg"
    assert experiment_api._image_media_type(
        experiment_api.Path("a.jpeg")) == "image/jpeg"
    assert experiment_api._image_media_type(
        experiment_api.Path("a.png")) == "image/png"
    assert experiment_api._image_media_type(
        experiment_api.Path("a.unknown")) == "application/octet-stream"


def test_compare_joins_scored_results_per_arm(run):
    response = client.get("/api/experiment/compare")
    assert response.status_code == 200
    [row] = response.json()
    assert row["run_id"] == RUN_ID
    assert row["arm"] == "A3"
    assert row["split"] == "pilot"
    assert row["status"] == "done"
    assert row["micro_f1"] == 0.84
    assert row["micro_f1_ci"] == [0.72, 0.91]
    assert row["mean_iou"] == 0.71
    assert row["cost"]["gpu_s_per_frame"] == 61.7
    assert row["bars"]["B1"]["pass"] is True


def test_compare_rows_carry_display_strings(run):
    [row] = client.get("/api/experiment/compare").json()
    display = row["display"]
    assert display["micro_f1"] == "84.0%"
    assert display["micro_f1_ci"] == "[72.0%, 91.0%]"
    assert display["mean_iou"] == "71.0%"
    assert display["gpu_s_per_frame"] == "61.7 s"
    assert display["peak_vram"] == "14.9 GB"
    assert display["usd_per_1k_frames"] == "—"
    assert display["per_class"]["person"]["recall"] == "80.0%"
    assert display["per_class"]["person"]["recall_fill"] == "80.0%"
    assert [bar["text"] for bar in display["bars"]] == [
        "PASS", "PASS", "PASS", "FAIL"]
    assert [bar["pass"] for bar in display["bars"]] == [True, True, True, False]
    # The id stays for traceability, the human name says what it means.
    assert [bar["id"] for bar in display["bars"]] == ["B1", "B2", "B3", "B5"]
    assert [bar["label"] for bar in display["bars"]] == [
        "B1 - Recall per class", "B2 - Precision per class",
        "B3 - Overall F1", "B5 - Box tightness"]
    assert all(bar["explainer"] for bar in display["bars"])


def test_compare_skips_runs_without_results(run):
    (run.run_dir / "results.json").unlink()
    assert client.get("/api/experiment/compare").json() == []


def test_compare_numbers_repeated_arm_runs_oldest_first(run, make_run):
    later_id = "20261210T090000Z__A3__pilot__cd34ef"
    make_run(run_id=later_id, meta={"started_at": "2026-12-10T09:00:00Z"})
    rows = client.get("/api/experiment/compare").json()
    assert [row["run_id"] for row in rows] == [RUN_ID, later_id]
    assert [row["version"] for row in rows] == [1, 2]
    assert [row["label"] for row in rows] == ["A3 v1", "A3 v2"]


def test_compare_single_run_arm_has_no_version_suffix(run):
    [row] = client.get("/api/experiment/compare").json()
    assert row["version"] == 1
    assert row["label"] == "A3"


def test_compare_columns_keep_only_columns_with_a_real_value(run):
    [row] = client.get("/api/experiment/compare").json()
    # The fixture has no $/1k rate: that column is never rendered.
    assert row["display"]["columns"] == [
        "split", "micro_f1", "mean_iou", "tightness",
        "gpu_s_per_frame", "wall_s_per_frame", "peak_vram"]


def test_compare_columns_drop_unmeasured_costs(run):
    (run.run_dir / "results.json").write_text(json.dumps(_results(cost={
        "gpu_s_per_frame": 0.0, "wall_s_per_frame": 0.0,
        "peak_vram_mb": 0, "usd_per_1k_frames": 0.0})), encoding="utf-8")
    [row] = client.get("/api/experiment/compare").json()
    for column in ("gpu_s_per_frame", "wall_s_per_frame", "peak_vram",
                   "usd_per_1k_frames"):
        assert column not in row["display"]["columns"]
    # Quality columns are real even when the cost columns are not.
    assert "micro_f1" in row["display"]["columns"]


def test_compare_columns_are_identical_on_every_row(run, make_run):
    make_run(run_id="20261210T090000Z__A3__pilot__cd34ef",
             meta={"started_at": "2026-12-10T09:00:00Z"})
    rows = client.get("/api/experiment/compare").json()
    columns = [row["display"]["columns"] for row in rows]
    assert columns[0] == columns[1]


# --- Geometry ---------------------------------------------------------------

def test_box_is_clamped_to_the_image_size():
    assert experiment_api._box([0, 0, 10**15, 10**15], (64, 48)) == (
        0, 0, 64, 48)
    assert experiment_api._box([-5, -5, 10, 10], (64, 48)) == (0, 0, 10, 10)
    assert experiment_api._box([30, 40, 10, 5], (64, 48)) == (10, 5, 30, 40)
    assert experiment_api._box([0, 0, float("nan"), 1], (64, 48)) is None


def test_huge_gold_coordinate_renders_quickly(run):
    """A human-edited 1e15 coordinate is clamped, so the dash loop is bounded."""
    huge = [0, 0, 10**15, 10**15]
    clamped = experiment_api._box(huge, IMAGE_SIZE)
    assert max(clamped) <= max(IMAGE_SIZE)
    references = json.loads((run.gold / "gold_references.json").read_text())
    references["person"][FRAME].append(
        {"box_xyxy": huge, "status": "good", "drawn": True})
    (run.gold / "gold_references.json").write_text(json.dumps(references))
    assert client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}").status_code == 200


def test_predictions_for_frame_prefers_the_last_row(run):
    _append(run.run_dir / "predictions.jsonl", json.dumps(_prediction(
        FRAME, boxes=[{"class": "mixer", "box_xyxy": [1, 1, 2, 2],
                       "score": 0.5, "sources": []}])) + "\n")
    boxes = experiment_api._predictions_for_frame(run.run_dir, FRAME)
    assert [box["class"] for box in boxes] == ["mixer"]


# --- System live ------------------------------------------------------------

def test_system_live_has_the_documented_keys():
    response = client.get("/api/system/live")
    assert response.status_code == 200
    body = response.json()
    assert {"gpu", "ram", "cpu_pct"} <= set(body)
    assert set(body["gpu"]) == {"util_pct", "mem_used_mb", "mem_total_mb",
                                "temp_c", "power_w"}
    assert set(body["ram"]) == {"used_mb", "total_mb"}


def test_system_live_carries_display_strings():
    body = client.get("/api/system/live").json()
    display = body["display"]
    assert display["gpu"]["util"] == "87.0%"
    assert display["gpu"]["temp"] == "71 °C"
    assert display["gpu"]["power"] == "220 W"
    assert display["gpu"]["vram"] == "14.9 GB / 24.0 GB"
    assert display["ram"]["text"] == "17.8 GB / 32.0 GB"
    assert display["cpu"]["text"] == "35.2%"
    assert body["disk"]["free_mb"] >= 0
    assert re.search(r"\d\.\d (B|KB|MB|GB|TB)$", display["disk"]["free"])


# --- Box outcomes endpoint ---------------------------------------------------

def outcomes_url(frame=FRAME, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return (f"/api/experiment/runs/{RUN_ID}/outcomes/{frame}"
            + (f"?{query}" if query else ""))


def test_outcomes_join_predictions_against_gold(run):
    body = client.get(outcomes_url()).json()
    assert body["gold"]["available"] is True
    assert body["summary"]["tp"] == 1
    assert body["summary"]["fp"] == 0
    assert body["summary"]["fn"] == 1
    assert body["summary"]["text"] == "TP 1 / FP 0 / FN 1"
    [row] = [row for row in body["rows"] if row["kind"] == "final"]
    assert row["outcome"] == "tp" and row["outcome_label"] == "Correct"
    assert row["iou"] == "0.69"
    assert row["verify"] is None
    [missed] = body["missed"]
    assert missed["class"] == "telehandler"


def test_outcomes_attach_the_verify_decision(run):
    _append(run.run_dir / "verify_boxes.jsonl", json.dumps({
        "frame": FRAME, "class": "person", "box_xyxy": [1, 2, 30, 30],
        "score": 0.91, "decision": "dropped", "reason": "ambiguous",
        "reply": "not sure"}))
    body = client.get(outcomes_url()).json()
    [row] = [row for row in body["rows"] if row["kind"] == "final"]
    assert row["verify"]["decision"] == "dropped"
    assert row["discarded"] is True
    assert body["summary"]["discarded"] == 1


def test_outcomes_missing_gold_file_is_honest(run):
    (run.gold / "gold_annotation.json").unlink()
    response = client.get(outcomes_url())
    assert response.status_code == 200
    body = response.json()
    assert body["gold"]["available"] is False
    assert any("gold annotations are missing" in note for note in body["notes"])
    assert body["rows"]  # the boxes are still listed, just not scored


def test_outcomes_malformed_gold_file_is_honest(run):
    (run.gold / "gold_annotation.json").write_text("{not json", encoding="utf-8")
    response = client.get(outcomes_url())
    assert response.status_code == 200
    assert response.json()["gold"]["available"] is False


def test_outcomes_unknown_class_is_listed_not_counted_as_fp(run):
    _append(run.run_dir / "verify_boxes.jsonl", json.dumps({
        "frame": FRAME, "class": "ufo", "box_xyxy": [200, 200, 260, 260],
        "score": 0.4, "decision": "kept", "reason": "future_reason",
        "reply": ""}))
    body = client.get(outcomes_url()).json()
    row = next(row for row in body["rows"] if row["class"] == "ufo")
    assert row["outcome"] == "unjudged"
    assert body["summary"]["fp"] == 0


def test_outcomes_run_id_allowlist_refuses_traversal(run):
    response = client.get("/api/experiment/runs/..%5C..%5Cetc/outcomes/x.jpg")
    assert response.status_code == 400


def test_outcomes_unknown_run_and_foreign_frame_are_not_found(run):
    assert client.get(
        "/api/experiment/runs/no-such-run/outcomes/x.jpg").status_code == 404
    assert client.get(outcomes_url(frame=OTHER_FRAME)).status_code == 404


def test_run_detail_carries_score_counts(run):
    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    assert display["score_counts"]["text"] == "TP 8 · FP 1 · FN 2"


def test_run_detail_without_results_has_no_score_counts(make_run):
    make_run(summary=False)
    display = client.get(f"/api/experiment/runs/{RUN_ID}").json()["display"]
    assert display["score_counts"]["text"] == "—"


# --- Checker definitions ----------------------------------------------------

def _write_configs(directory, person_text=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "discriminators_person.yaml").write_text(
        person_text if person_text is not None else
        "meta:\n  class: person\nlabels:\n  - person\n  - other\n"
        "feature_question: |\n  1. human_feature_visible: can you see one?\n"
        "feature_rule:\n  require_all: [human_feature_visible]\n"
        "  veto_flags: [vest_only]\n"
        "sharpened: |\n  Decide whether a person is visible.\n",
        encoding="utf-8")
    (directory / "discriminators_telehandler.yaml").write_text(
        "meta:\n  class: telehandler\nfeature_question: |\n  1. chassis_visible?\n"
        "feature_rule:\n  require_all: [chassis_visible]\n"
        "sharpened: |\n  Decide what the machine is.\n",
        encoding="utf-8")
    (directory / "discriminators_mixer.yaml").write_text(
        "meta:\n  class: concrete_mixer_truck\nfeature_question: |\n"
        "  1. drum_visible?\nfeature_rule:\n  require_all: [drum_visible]\n"
        "sharpened: |\n  Decide whether a drum is visible.\n",
        encoding="utf-8")


def test_definitions_list_each_class_question_plainly(tmp_path, monkeypatch):
    configs = tmp_path / "configs"
    _write_configs(configs)
    monkeypatch.setattr(experiment_api, "DISCRIMINATOR_DIR", configs)

    body = client.get("/api/experiment/definitions").json()

    assert [entry["class"] for entry in body["classes"]] == [
        "person", "telehandler", "mixer"]
    person = body["classes"][0]
    assert person["label"] == "Person"
    assert person["config_class"] == "person"
    assert "human_feature_visible" in person["feature_question"]
    assert person["rule_text"] == (
        "Requires all of: human_feature_visible. Vetoes: vest_only.")
    assert person["sharpened"] == "Decide whether a person is visible."
    assert person["labels"] == ["person", "other"]
    assert body["notes"] == []


def test_definitions_missing_and_malformed_files_are_notes(tmp_path, monkeypatch):
    configs = tmp_path / "configs"
    _write_configs(configs, person_text="meta: [unclosed")
    (configs / "discriminators_mixer.yaml").unlink()
    monkeypatch.setattr(experiment_api, "DISCRIMINATOR_DIR", configs)

    response = client.get("/api/experiment/definitions")

    assert response.status_code == 200
    body = response.json()
    joined = " ".join(body["notes"])
    assert "discriminators_person.yaml" in joined
    assert "discriminators_mixer.yaml" in joined
    assert "could not be read" in joined
    # A broken file never hides the other classes.
    assert next(entry for entry in body["classes"]
                if entry["class"] == "telehandler")["feature_question"]


def test_definitions_have_no_request_input(tmp_path, monkeypatch):
    """The file names are fixed settings: a query can never choose a file."""
    configs = tmp_path / "configs"
    _write_configs(configs)
    monkeypatch.setattr(experiment_api, "DISCRIMINATOR_DIR", configs)

    first = client.get("/api/experiment/definitions").json()
    second = client.get(
        "/api/experiment/definitions",
        params={"file": "../../etc/passwd", "path": "C:/Windows/win.ini"}).json()

    assert first == second


# --- Experiment grouping and the viewer match -------------------------------

def test_experiments_without_a_registry_keep_the_legacy_arm_split_groups(make_run):
    make_run(run_id="20261209T140322Z__A3__pilot__aa11bb")
    make_run(run_id="20261210T100000Z__A3__pilot__bb22cc",
             meta={"started_at": "2026-12-10T10:00:00Z"})
    make_run(run_id="20261209T150000Z__A1__pilot__cc33dd",
             meta={"arm": "A1", "started_at": "2026-12-09T15:00:00Z"})
    make_run(run_id="20261209T160000Z__A3__sealed__dd44ee",
             meta={"split": "sealed", "started_at": "2026-12-09T16:00:00Z"})

    tree = client.get("/api/experiment/experiments").json()

    assert [entry["experiment_id"] for entry in tree["experiments"]] == [
        "a3-pilot", "a3-sealed", "a1-pilot"]
    assert [entry["run_count"] for entry in tree["experiments"]] == [2, 1, 1]
    assert tree["experiments"][0]["label"] == "A3 · pilot"
    assert tree["unassigned"] == {"run_count": 0, "runs": []}
    arm = tree["experiments"][0]["arms"][0]
    assert arm["arm"] == "A3"
    assert arm["show_versions"] is True
    # Versions are chronological, oldest first, whatever the store order.
    assert [version["run_id"] for version in arm["versions"]] == [
        "20261209T140322Z__A3__pilot__aa11bb",
        "20261210T100000Z__A3__pilot__bb22cc"]
    assert [version["label"] for version in arm["versions"]] == [
        "A3 v1", "A3 v2"]
    # The same local-time label a run row prints.
    from dashboard import experiment_view
    assert tree["experiments"][0]["latest_time"] == \
        experiment_view.time_label("2026-12-10T10:00:00Z")
    assert arm["versions"][0]["started_label"] == \
        experiment_view.time_label("2026-12-09T14:03:22Z")
    assert "not recorded" not in tree["experiments"][0]["latest_time"]


def test_experiments_use_the_registry_when_it_exists(make_run, monkeypatch):
    first = make_run(run_id="20261209T140322Z__A3__pilot__aa11bb")
    second = make_run(run_id="20261210T100000Z__A3__pilot__bb22cc",
                      meta={"started_at": "2026-12-10T10:00:00Z"})
    other = make_run(run_id="20261209T150000Z__A1__pilot__cc33dd",
                     meta={"arm": "A1", "started_at": "2026-12-09T15:00:00Z"})
    stray = make_run(run_id="20261211T090000Z__A2__pilot__ee55ff",
                     meta={"arm": "A2", "started_at": "2026-12-11T09:00:00Z"})
    records = [
        SimpleNamespace(experiment_id="exp-20261210-1", label="Experiment 1",
                        date="2026-12-10", split="pilot",
                        legacy_runs=[first.run_dir.name, second.run_dir.name]),
        SimpleNamespace(experiment_id="exp-20261209-1", label="Experiment 2",
                        date="2026-12-09", split="pilot",
                        legacy_runs=[other.run_dir.name]),
    ]
    monkeypatch.setattr(experiment_api.experiment_store, "list_experiments",
                        lambda root: records, raising=False)

    tree = client.get("/api/experiment/experiments").json()

    assert [entry["label"] for entry in tree["experiments"]] == [
        "Experiment 1", "Experiment 2"]
    assert [entry["run_count"] for entry in tree["experiments"]] == [2, 1]
    assert tree["experiments"][0]["date_label"] == "10 Dec 2026"
    assert tree["experiments"][0]["arms"][0]["show_versions"] is True
    assert tree["experiments"][1]["arms"][0]["show_versions"] is False
    # A run no record names is not silently merged into one of them.
    assert tree["unassigned"]["run_count"] == 1
    assert tree["unassigned"]["runs"][0]["run_id"] == stray.run_dir.name


def test_the_experiment_narrative_endpoint_is_removed(run):
    """The list payload is the tree; the per-experiment narrative is gone."""
    assert client.get("/api/experiment/experiments/a3-pilot").status_code == 404


def test_run_detail_carries_the_experiment_breadcrumb(run):
    block = client.get(f"/api/experiment/runs/{RUN_ID}").json()["experiment"]
    assert block["experiment_id"] == "a3-pilot"
    assert block["arm"] == "A3"
    assert block["version"] == 1
    assert block["version_label"] == "A3"
    assert block["show_versions"] is False
    assert block["run_count"] == 1
    assert block["prev_run_id"] is None and block["next_run_id"] is None


def test_run_detail_carries_the_staged_narrative(run):
    body = client.get(f"/api/experiment/runs/{RUN_ID}").json()
    stages = body["stages"]
    assert stages["purpose"].startswith("This experiment ")
    assert [row["name"] for row in stages["stages"]] == ["tile", "detect", "fuse"]
    assert stages["missing"]


def test_outcomes_carry_the_two_tab_match_view(run):
    body = client.get(outcomes_url()).json()
    match = body["match"]
    assert [tab["label"] for tab in match["tabs"]] == [
        "Ground truth", "Experiment result"]
    # One legend: colour is the outcome, style is the source/decision.
    styles = [item["style"] for item in match["legend"]["items"]]
    assert "accurate" in styles and "missed" in styles and "gold" in styles
    gt_masters = {master["value"]: master["checked"]
                  for master in match["tabs"][0]["masters"]}
    assert gt_masters == {"ground_truth": True, "output": False}
    assert match["stats"]["scored"] is True
    assert "correct" in match["stats"]["text"]
    assert match["canvas"] == {"width": 320, "height": 240}
    assert match["ground_truth"][0]["class"] == "person"
    gt = match["ground_truth"][0]
    assert gt["rect"]["width"] > 0
    # The fixture prediction matches the person gold box: accurate.
    accurate = next(row for row in match["result"]
                    if row["category"] == "accurate")
    assert accurate["iou"] == "0.69"
    assert "accurate" in accurate["title"].lower()
    assert match["counts"]["missed"] == 1
    assert "Ground truth has 2 objects" in match["tabs"][1]["summary"]


def test_outcomes_match_without_canvas_lists_boxes_but_does_not_draw(make_run):
    fixture = make_run()
    (fixture.gold / "frame_index.json").write_text(json.dumps({
        "schema": 1, "frames": {FRAME: str(fixture.gold / "missing.png"),
                               FRAME_2: str(fixture.gold / "missing.png")}}))
    match = client.get(outcomes_url()).json()["match"]
    assert match["canvas"] is None
    assert match["ground_truth"][0]["rect"] is None
    assert any("not drawn" in note for note in match["notes"])


def test_outcomes_carry_the_stage_strip(run):
    body = client.get(outcomes_url()).json()
    strip = body["stage_tabs"]
    names = [stage["name"] for stage in strip["stages"]]
    assert names[:4] == ["tile", "detect", "nms", "tighten"]
    assert "verify" in names and names[-1] == "fuse"
    assert strip["order_text"] == " → ".join(names)
    assert all(stage["what"].strip() for stage in strip["stages"])
    by_name = {stage["name"]: stage for stage in strip["stages"]}
    # The summary records tile time, but this frame has no tiling row.
    assert "Time in this run:" in " ".join(by_name["tile"]["lines"])
    assert "No tiling row was recorded for this frame." in by_name["tile"]["lines"]
    assert by_name["detect"]["state"] == "recorded"
    assert any(line.startswith("Last frame:") for line in by_name["detect"]["lines"])
    assert by_name["fuse"]["state"] == "recorded"
    assert "1 final box on this frame" in by_name["fuse"]["lines"]
    assert by_name["fuse"]["layers"] == ["result"]
    assert by_name["fuse"]["tab"] == "result"
    assert by_name["track"]["state"] == "not recorded"


def test_run_detail_carries_the_frame_gallery(run):
    gallery = client.get(f"/api/experiment/runs/{RUN_ID}").json()["gallery"]
    assert gallery["count"] == 2
    assert [item["frame"] for item in gallery["items"]] == [FRAME, FRAME_2]
    assert [item["label"] for item in gallery["items"]] == ["Frame 1", "Frame 2"]
    assert gallery["items"][0]["selected"] is True
    assert all(item["servable"] for item in gallery["items"])
    assert gallery["note"] == ""


def test_run_detail_gallery_marks_a_missing_image(make_run):
    fixture = make_run()
    (fixture.gold / "frame_index.json").write_text(json.dumps({
        "schema": 1,
        "frames": {FRAME: str(fixture.gold / "missing.png"),
                   FRAME_2: str(fixture.gold / "frame.png")}}))
    gallery = client.get(f"/api/experiment/runs/{RUN_ID}").json()["gallery"]
    assert [item["servable"] for item in gallery["items"]] == [False, True]
    assert gallery["note"] == ("1 of 2 frames have no servable image; "
                               "their tile says so.")


def test_preview_max_bounds_the_gallery_thumbnail(run):
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}?plain=1&max=64")
    assert response.status_code == 200
    image = Image.open(io.BytesIO(response.content))
    assert max(image.size) <= 64
    assert image.size == (64, 64 * IMAGE_SIZE[1] // IMAGE_SIZE[0])


def test_preview_max_is_validated(run):
    base = f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}"
    assert client.get(base + "?max=10").status_code == 422
    assert client.get(base + f"?max={experiment_api.PREVIEW_MAX_SIDE + 1}"
                      ).status_code == 422


def test_plain_preview_serves_the_bare_thumbnail(run):
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/preview/{FRAME}?plain=1")
    assert response.status_code == 200
    image = Image.open(io.BytesIO(response.content)).convert("RGB")
    # No predicted/gold box and no legend: the points where the boxed preview
    # draws a class-coloured outline are not class colours here.
    assert image.getpixel((1, 2)) != experiment_api.CLASS_COLORS["person"]
    assert image.getpixel((5, 5)) != experiment_api.CLASS_COLORS["telehandler"]
