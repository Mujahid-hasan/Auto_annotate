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
    "experiment_id": "exp-20261209-1",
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
        "exit_status": "ok",
        "exit_code": 0,
    }
    payload.update(overrides)
    return payload


def test_create_writes_a_schema_valid_run_json(tmp_path):
    store = _create(tmp_path)

    run_path = store.run_dir / "run.json"
    payload = json.loads(run_path.read_text(encoding="utf-8"))
    assert payload["schema"] == 2
    assert payload["run_id"] == RUN_ID
    assert payload["experiment_id"] == "exp-20261209-1"
    assert payload["arm"] == "A3"
    assert payload["split"] == "pilot"
    assert payload["frames"] == RUN_META["frames"]
    assert payload["services"]["detector"] == "yolo11l@9090"
    # Canonical bytes: sorted keys, one trailing newline, no CRLF.
    assert run_path.read_text(encoding="utf-8") == (
        json.dumps(payload, sort_keys=True) + "\n")
    assert b"\r" not in run_path.read_bytes()


def test_schema_one_run_json_stays_valid_and_unchanged(tmp_path):
    """Legacy runs are never migrated: schema 1 keeps its 11 fields."""
    from experiment.record import RunStore

    legacy = {"schema": 1, "run_id": RUN_ID, **{
        key: value for key, value in RUN_META.items()
        if key != "experiment_id"}}
    run_dir = tmp_path / "runs" / RUN_ID
    run_dir.mkdir(parents=True)
    raw = json.dumps(legacy, sort_keys=True) + "\n"
    (run_dir / "run.json").write_text(raw, encoding="utf-8")

    store = RunStore.open(run_dir)

    assert store.run_dir == run_dir
    assert (run_dir / "run.json").read_text(encoding="utf-8") == raw


def test_schema_two_requires_an_experiment_id(tmp_path):
    from experiment.record import RunStore

    meta = dict(RUN_META)
    del meta["experiment_id"]

    with pytest.raises(ValueError, match="experiment_id"):
        RunStore.create(tmp_path / "runs", RUN_ID, meta)


def test_schema_two_rejects_a_malformed_experiment_id(tmp_path):
    from experiment.record import RunStore

    with pytest.raises(ValueError, match="experiment_id"):
        RunStore.create(
            tmp_path / "runs", RUN_ID,
            {**RUN_META, "experiment_id": "experiment one"})
    assert not (tmp_path / "runs" / RUN_ID).exists()


def test_unsupported_schema_is_refused(tmp_path):
    from experiment.record import validate_run_meta

    with pytest.raises(ValueError, match="unsupported schema"):
        validate_run_meta({"schema": 3, "run_id": RUN_ID})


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

    # The torn fragment was dropped, so every remaining line parses and the
    # repaired stream can be reopened strictly.
    assert [row["seq"] for row in _jsonl(store.run_dir / "stats.jsonl")] == [
        7, 8]
    RunStore.open(store.run_dir).append_stats(_stats(9))


def test_corrupt_middle_line_raises_with_its_line_number(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.append_stats(_stats(1))
    with open(store.run_dir / "stats.jsonl", "a", encoding="utf-8",
              newline="\n") as handle:
        handle.write("{not json\n")
    store.append_stats(_stats(3))

    with pytest.raises(ValueError, match=":2:"):
        RunStore.open(store.run_dir)


def test_valid_unterminated_tail_is_preserved_on_append(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.append_stats(_stats(1))
    # A complete record that lost only its trailing newline must not be
    # deleted by the next append.
    with open(store.run_dir / "stats.jsonl", "a", encoding="utf-8",
              newline="\n") as handle:
        handle.write(json.dumps(_stats(2), sort_keys=True))

    reopened = RunStore.open(store.run_dir)
    reopened.append_stats(_stats(3))

    assert [row["seq"] for row in _jsonl(store.run_dir / "stats.jsonl")] == [
        1, 2, 3]


def test_newline_terminated_garbage_tail_raises_on_open(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.append_stats(_stats(1))
    # With its newline this is a COMPLETE line, not a torn write: it is an
    # error, never silently dropped.
    with open(store.run_dir / "stats.jsonl", "a", encoding="utf-8",
              newline="\n") as handle:
        handle.write("{not json\n")

    with pytest.raises(ValueError, match=":2:"):
        RunStore.open(store.run_dir)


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
    assert payload["exit_status"] == "ok"
    assert payload["exit_code"] == 0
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


@pytest.mark.parametrize("overrides, match", [
    ({"exit_status": 0}, "exit_status"),
    ({"exit_status": "maybe"}, "exit_status"),
    ({"exit_code": -1}, "exit_code"),
    ({"exit_code": "0"}, "exit_code"),
])
def test_summary_rejects_invalid_exit_fields(tmp_path, overrides, match):
    """exit_status is the ok|failed enum; exit_code is the process code."""
    store = _create(tmp_path)

    with pytest.raises(ValueError, match=match):
        store.write_summary(_summary(**overrides))

    assert not (store.run_dir / "summary.json").exists()


def test_jsonl_output_is_canonical_and_lf_only(tmp_path):
    store = _create(tmp_path)
    store.append_event(_event(1))

    raw = (store.run_dir / "events.jsonl").read_bytes()
    assert b"\r" not in raw
    line = raw.decode("utf-8").splitlines()[0]
    assert line == json.dumps(json.loads(line), sort_keys=True)
    assert line.startswith('{"level":')


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_canonical_json_refuses_non_finite_numbers(tmp_path, value):
    """Every artifact is strict JSON, so a non-finite value never lands."""
    from experiment.record import write_canonical_json

    out = tmp_path / "artifact.json"
    with pytest.raises(ValueError, match="JSON compliant"):
        write_canonical_json(out, {"value": value})
    assert not out.exists()


@pytest.mark.parametrize("run_id", ["..\\escaped", "../escaped", "has space"])
def test_create_rejects_an_escaping_run_id(tmp_path, run_id):
    from experiment.record import RunStore

    with pytest.raises(ValueError, match="run_id"):
        RunStore.create(tmp_path / "runs", run_id, dict(RUN_META))

    assert list(tmp_path.iterdir()) == []


def test_create_rejects_an_absolute_run_id(tmp_path):
    from experiment.record import RunStore

    with pytest.raises(ValueError, match="run_id"):
        RunStore.create(tmp_path / "runs", str(tmp_path / "absolute"),
                        dict(RUN_META))

    assert list(tmp_path.iterdir()) == []


def test_appends_are_rejected_after_summary(tmp_path):
    from experiment.record import RunStore

    store = _create(tmp_path)
    store.write_summary(_summary())

    with pytest.raises(RuntimeError, match="finalized"):
        store.append_prediction(_prediction())
    with pytest.raises(RuntimeError, match="finalized"):
        store.append_stats(_stats(1))
    with pytest.raises(RuntimeError, match="finalized"):
        store.append_event(_event(1))

    # A freshly opened store sees the summary on disk, not just in memory.
    reopened = RunStore.open(store.run_dir)
    with pytest.raises(RuntimeError, match="finalized"):
        reopened.append_stats(_stats(1))

    assert (store.run_dir / "stats.jsonl").read_bytes() == b""
    assert (store.run_dir / "predictions.jsonl").read_bytes() == b""
    assert (store.run_dir / "events.jsonl").read_bytes() == b""


def test_score_outside_unit_interval_is_rejected(tmp_path):
    store = _create(tmp_path)

    for score in (1.2, -0.1):
        record = _prediction()
        record["boxes"][0]["score"] = score
        with pytest.raises(ValueError, match="score"):
            store.append_prediction(record)


def test_summary_frames_done_cannot_exceed_total(tmp_path):
    store = _create(tmp_path)

    with pytest.raises(ValueError, match="frames_done"):
        store.write_summary(_summary(frames_done=21, frames_total=20))

    assert not (store.run_dir / "summary.json").exists()


def test_failed_create_cleans_up_and_a_retry_succeeds(tmp_path, monkeypatch):
    from experiment import record

    def failing_write(path, payload):
        raise OSError("disk full")

    monkeypatch.setattr(record, "_write_json", failing_write)
    with pytest.raises(OSError, match="disk full"):
        record.RunStore.create(tmp_path / "runs", RUN_ID, dict(RUN_META))
    assert not (tmp_path / "runs" / RUN_ID).exists()

    monkeypatch.undo()
    store = record.RunStore.create(tmp_path / "runs", RUN_ID, dict(RUN_META))
    assert (store.run_dir / "run.json").is_file()


def test_constructor_rejects_a_non_run_directory(tmp_path):
    from experiment.record import RunStore

    bogus = tmp_path / "bogus"
    bogus.mkdir()

    with pytest.raises(FileNotFoundError):
        RunStore(bogus)
    with pytest.raises(FileNotFoundError):
        RunStore.open(bogus)
    assert list(bogus.iterdir()) == []


def test_constructor_rejects_a_corrupt_run_json(tmp_path):
    from experiment.record import RunStore

    bogus = tmp_path / "bogus"
    bogus.mkdir()
    (bogus / "run.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid JSON"):
        RunStore(bogus)
