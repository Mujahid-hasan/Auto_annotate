"""Run store: immutable, schema-validated artifacts (Task 1.2).

Written first (TDD RED): ``experiment.record`` does not exist yet. Every
fixture lives in ``tmp_path``; no real run directory is written.
"""

import json
import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

RUN_ID = "20261209T140322Z__A3__pilot__ab12cd"

RUN_META = {
    "arm": "A3",
    "config_sha256": "a" * 64,
    "git_sha": "b" * 40,
    "split": "pilot",
    "frames": ["20260907_010840__3391786.jpg", "20260907_010841__3391787.jpg"],
    "benchmark_lock_sha256": "c" * 64,
    "services": {"detector": "yolo11l@9090", "sam3": "sam3@8090",
                 "vlm": "qwen3-vl"},
    "started_at": "2026-12-09T14:03:22Z",
    "host": "ws-01",
}


def _create(tmp_path):
    from experiment.record import RunStore

    return RunStore.create(tmp_path / "runs", RUN_ID, dict(RUN_META))


def _jsonl(path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines()]


def _complete_jsonl(path):
    """Parse every line, skipping a torn one left by a simulated crash."""
    rows = []
    for line in path.read_text(encoding="utf-8").split("\n"):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _stats(seq, **overrides):
    row = {
        "seq": seq,
        "ts": "2026-12-09T14:03:22Z",
        "mono_s": 1234.5,
        "frame_idx": 7,
        "frames_total": 20,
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


def _prediction(**overrides):
    record = {
        "frame": "20260907_010840__3391786.jpg",
        "arm": "A3",
        "seed": 0,
        "boxes": [{
            "class": "person",
            "box_xyxy": [3927.0, 3154.4, 4019.3, 3349.1],
            "score": 0.91,
            "sources": ["detect", "tighten", "verify"],
        }],
        "timing_ms": {"tile": 12, "detect": 410, "tighten": 220,
                      "verify": 1800, "fuse": 3, "total": 2445},
        "stages": {"detect": {"candidates": 14},
                   "verify": {"in": 12, "accepted": 8}},
    }
    record.update(overrides)
    return record


def _event(seq, **overrides):
    event = {"seq": seq, "ts": "2026-12-09T14:03:22Z", "level": "info",
             "stage": None, "message": "run started"}
    event.update(overrides)
    return event


def _summary(**overrides):
    payload = {
        "schema": 1,
        "run_id": RUN_ID,
        "frames_total": 20,
        "frames_done": 20,
        "gpu_s_total": 123.4,
        "wall_s_total": 456.7,
        "peak_vram_mb": 15234,
        "stage_ms": {"tile": 240, "detect": 8200, "fuse": 60},
        "per_class": {"person": {"candidates": 14, "accepted": 8}},
        "exit_status": 0,
    }
    payload.update(overrides)
    return payload


def test_create_writes_a_schema_valid_run_json(tmp_path):
    store = _create(tmp_path)

    run_path = store.run_dir / "run.json"
    payload = json.loads(run_path.read_text(encoding="utf-8"))
    assert payload["schema"] == 1
    assert payload["run_id"] == RUN_ID
    assert payload["arm"] == "A3"
    assert payload["split"] == "pilot"
    assert payload["frames"] == RUN_META["frames"]
    assert payload["services"]["detector"] == "yolo11l@9090"
    # Canonical bytes: sorted keys, one trailing newline, no CRLF.
    assert run_path.read_text(encoding="utf-8") == (
        json.dumps(payload, sort_keys=True) + "\n")
    assert b"\r" not in run_path.read_bytes()


def test_create_initialises_the_append_only_streams(tmp_path):
    store = _create(tmp_path)

    for name in ("predictions.jsonl", "stats.jsonl", "events.jsonl"):
        assert (store.run_dir / name).read_bytes() == b""
    assert not (store.run_dir / "summary.json").exists()


def test_create_twice_raises_run_exists(tmp_path):
    from experiment.record import RunExistsError, RunStore

    _create(tmp_path)
    with pytest.raises(RunExistsError):
        RunStore.create(tmp_path / "runs", RUN_ID, dict(RUN_META))


def test_create_rejects_unknown_run_meta_field(tmp_path):
    from experiment.record import RunStore

    with pytest.raises(ValueError, match="unknown field"):
        RunStore.create(tmp_path / "runs", RUN_ID, {**RUN_META, "extra": 1})
    assert not (tmp_path / "runs" / RUN_ID).exists()


def test_create_rejects_missing_run_meta_field(tmp_path):
    from experiment.record import RunStore

    meta = dict(RUN_META)
    del meta["git_sha"]
    with pytest.raises(ValueError, match="missing required field"):
        RunStore.create(tmp_path / "runs", RUN_ID, meta)


def test_open_requires_a_run_directory(tmp_path):
    from experiment.record import RunStore

    with pytest.raises(FileNotFoundError):
        RunStore.open(tmp_path / "missing")


def test_append_stats_requires_strictly_increasing_seq(tmp_path):
    store = _create(tmp_path)
    store.append_stats(_stats(1))
    store.append_stats(_stats(2))

    with pytest.raises(ValueError, match="seq"):
        store.append_stats(_stats(2))
    with pytest.raises(ValueError, match="seq"):
        store.append_stats(_stats(1))

    assert [row["seq"] for row in _jsonl(store.run_dir / "stats.jsonl")] == [
        1, 2]


def test_reopened_store_still_enforces_seq(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.append_stats(_stats(5))
    store.append_event(_event(3))

    reopened = RunStore.open(store.run_dir)
    with pytest.raises(ValueError, match="seq"):
        reopened.append_stats(_stats(5))
    with pytest.raises(ValueError, match="seq"):
        reopened.append_event(_event(3))

    reopened.append_stats(_stats(6))
    reopened.append_event(_event(4))


def test_reopen_tolerates_a_half_written_last_line(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.append_stats(_stats(7))
    with open(store.run_dir / "stats.jsonl", "a", encoding="utf-8",
              newline="\n") as handle:
        handle.write('{"seq": 8, "ts": "torn')

    reopened = RunStore.open(store.run_dir)
    reopened.append_stats(_stats(8))

    assert [row["seq"] for row in
            _complete_jsonl(store.run_dir / "stats.jsonl")] == [7, 8]


def test_stats_allows_null_eta_and_null_gpu(tmp_path):
    store = _create(tmp_path)
    store.append_stats(_stats(1, eta_s=None, gpu=None))

    row = _jsonl(store.run_dir / "stats.jsonl")[0]
    assert row["eta_s"] is None
    assert row["gpu"] is None


def test_stats_with_unknown_field_is_rejected(tmp_path):
    store = _create(tmp_path)

    with pytest.raises(ValueError, match="unknown field"):
        store.append_stats(_stats(1, extra=1))
    assert (store.run_dir / "stats.jsonl").read_bytes() == b""


def test_append_prediction_round_trips(tmp_path):
    store = _create(tmp_path)
    record = _prediction()

    store.append_prediction(record)

    assert _jsonl(store.run_dir / "predictions.jsonl") == [record]


def test_prediction_with_unknown_field_is_rejected(tmp_path):
    store = _create(tmp_path)

    with pytest.raises(ValueError, match="unknown field"):
        store.append_prediction(_prediction(extra=1))
    assert (store.run_dir / "predictions.jsonl").read_bytes() == b""


def test_prediction_box_with_unmapped_field_is_rejected(tmp_path):
    """The fixed mapping: a Box field under its dataclass name is unknown."""
    store = _create(tmp_path)
    record = _prediction()
    box = record["boxes"][0]
    box["xyxy"] = box.pop("box_xyxy")

    with pytest.raises(ValueError, match="unknown field"):
        store.append_prediction(record)


def test_append_event_round_trips(tmp_path):
    store = _create(tmp_path)
    event = _event(1)

    store.append_event(event)

    assert _jsonl(store.run_dir / "events.jsonl") == [event]


def test_event_rejects_unknown_level(tmp_path):
    store = _create(tmp_path)

    with pytest.raises(ValueError, match="unknown level"):
        store.append_event(_event(1, level="fatal"))


def test_write_summary_is_atomic_and_cannot_repeat(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.write_summary(_summary())

    summary_path = store.run_dir / "summary.json"
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    assert payload["exit_status"] == 0
    assert payload["per_class"]["person"] == {"candidates": 14,
                                              "accepted": 8}
    assert summary_path.read_text(encoding="utf-8") == (
        json.dumps(payload, sort_keys=True) + "\n")
    assert not list(store.run_dir.glob("*.tmp"))

    with pytest.raises(RuntimeError):
        store.write_summary(_summary())

    reopened = RunStore.open(store.run_dir)
    with pytest.raises(RuntimeError):
        reopened.write_summary(_summary())


def test_invalid_summary_writes_nothing(tmp_path):
    store = _create(tmp_path)

    with pytest.raises(ValueError, match="unknown field"):
        store.write_summary(_summary(extra=1))

    assert not (store.run_dir / "summary.json").exists()
    assert not list(store.run_dir.glob("*.tmp"))


def test_jsonl_output_is_canonical_and_lf_only(tmp_path):
    store = _create(tmp_path)
    store.append_event(_event(1))

    raw = (store.run_dir / "events.jsonl").read_bytes()
    assert b"\r" not in raw
    line = raw.decode("utf-8").splitlines()[0]
    assert line == json.dumps(json.loads(line), sort_keys=True)
    assert line.startswith('{"level":')
