"""Experiment run store: read-only run listing and JSONL tailers (Task 6.1).

Written first (TDD RED): ``dashboard.experiment_store`` does not exist yet.
Every fixture is a fabricated run directory in ``tmp_path``, mirroring the
on-disk layout of ``scripts/annotation/experiment/record.py``; no real run is
written or touched.
"""

import json

from dashboard import experiment_store

RUN_META = {
    "schema": 1,
    "run_id": "20261209T140322Z__A3__pilot__ab12cd",
    "arm": "A3",
    "config_sha256": "a" * 64,
    "git_sha": "b" * 40,
    "split": "pilot",
    "frames": ["20260907_010840__3391786.jpg", "20260907_010841__3391787.jpg"],
    "benchmark_lock_sha256": "c" * 64,
    "services": {"detector": "yolo11l@9090"},
    "started_at": "2026-12-09T14:03:22Z",
    "host": "ws-01",
}


def _run(root, run_id, *, started_at="2026-12-09T14:03:22Z", arm="A3",
         split="pilot", summary=None):
    """One fabricated run directory: run.json, the streams, a summary."""
    run_dir = root / run_id
    run_dir.mkdir(parents=True)
    meta = dict(RUN_META, run_id=run_id, started_at=started_at, arm=arm,
                split=split)
    (run_dir / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    for name in ("predictions.jsonl", "stats.jsonl", "events.jsonl"):
        (run_dir / name).touch()
    if summary is not None:
        (run_dir / "summary.json").write_text(
            json.dumps(summary), encoding="utf-8")
    return run_dir


def _summary(**overrides):
    payload = {
        "schema": 1,
        "run_id": "20261209T140322Z__A3__pilot__ab12cd",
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


def _append(path, *lines):
    """Append raw text lines exactly as given (no newline is added)."""
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for line in lines:
            handle.write(line)


def _append_stats(run_dir, *rows):
    _append(run_dir / "stats.jsonl",
            *[json.dumps(row) + "\n" for row in rows])


def _snapshot(run_dir):
    """Every file's (size, mtime_ns): a read must leave all of them equal."""
    return {
        str(path.relative_to(run_dir)): (
            path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(run_dir.rglob("*")) if path.is_file()
    }


# --- Run listing ------------------------------------------------------------

def test_list_runs_newest_first_by_recorded_started_at(tmp_path):
    _run(tmp_path, "run-old", started_at="2026-12-09T10:00:00Z")
    _run(tmp_path, "run-new", started_at="2026-12-09T12:00:00Z")
    _run(tmp_path, "run-mid", started_at="2026-12-09T11:00:00Z")

    runs = experiment_store.list_runs(tmp_path)

    assert [run.run_id for run in runs] == ["run-new", "run-mid", "run-old"]


def test_list_runs_ties_break_by_run_id_descending(tmp_path):
    same = "2026-12-09T12:00:00Z"
    _run(tmp_path, "run-a", started_at=same)
    _run(tmp_path, "run-b", started_at=same)

    runs = experiment_store.list_runs(tmp_path)

    assert [run.run_id for run in runs] == ["run-b", "run-a"]


def test_list_runs_skips_non_runs_and_an_unreadable_run_json(tmp_path):
    _run(tmp_path, "run-1")
    (tmp_path / "DECISION.md").write_text("not a run", encoding="utf-8")
    (tmp_path / "empty-dir").mkdir()
    broken = tmp_path / "broken-run"
    broken.mkdir()
    (broken / "run.json").write_text("{not json", encoding="utf-8")

    runs = experiment_store.list_runs(tmp_path)

    assert [run.run_id for run in runs] == ["run-1"]


def test_list_runs_on_a_missing_out_root_is_empty(tmp_path):
    assert experiment_store.list_runs(tmp_path / "does-not-exist") == []


# --- Status -----------------------------------------------------------------

def test_run_without_summary_reports_running(tmp_path):
    run_dir = _run(tmp_path, "run-1")

    info = experiment_store.read_run(run_dir)

    assert info.status == "running"
    assert info.exit_code is None
    assert info.arm == "A3"
    assert info.split == "pilot"


def test_summary_with_failed_exit_status_reports_failed(tmp_path):
    run_dir = _run(
        tmp_path, "run-1",
        summary=_summary(exit_status="failed", exit_code=1))

    info = experiment_store.read_run(run_dir)

    assert info.status == "failed"
    assert info.exit_code == 1


def test_summary_with_ok_exit_status_reports_done(tmp_path):
    run_dir = _run(tmp_path, "run-1", summary=_summary())

    info = experiment_store.read_run(run_dir)

    assert info.status == "done"
    assert info.frames_done == 20
    assert info.frames_total == 20
    assert info.elapsed_s == 456.7


def test_running_run_reports_its_last_stats_row(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    _append_stats(
        run_dir,
        _stats(1, frame_idx=3, elapsed_s=120.0, eta_s=900.0, stage="detect"),
        _stats(2, frame_idx=4, elapsed_s=180.0, eta_s=800.0, stage="verify"))

    info = experiment_store.read_run(run_dir)

    assert info.status == "running"
    assert info.frames_done == 4
    assert info.frames_total == 20
    assert info.elapsed_s == 180.0
    assert info.eta_s == 800.0
    assert info.stage == "verify"


def test_read_run_on_a_non_run_directory_is_none(tmp_path):
    (tmp_path / "empty-dir").mkdir()

    assert experiment_store.read_run(tmp_path / "empty-dir") is None


# --- Stats tailing ----------------------------------------------------------

def test_read_stats_since_seq(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    _append_stats(run_dir, *[_stats(seq) for seq in range(1, 6)])

    assert [row["seq"] for row in
            experiment_store.read_stats_since(run_dir, 2)] == [3, 4, 5]
    assert experiment_store.read_stats_since(run_dir, 5) == []
    assert [row["seq"] for row in
            experiment_store.read_stats_since(run_dir, 0)] == [1, 2, 3, 4, 5]


def test_stats_tailer_reads_only_new_bytes(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    stats_path = run_dir / "stats.jsonl"
    _append_stats(run_dir, _stats(1), _stats(2))

    tailer = experiment_store.StatsTailer(run_dir)
    assert [row["seq"] for row in tailer.read()] == [1, 2]
    first_offset = tailer.offset
    assert first_offset == stats_path.stat().st_size

    _append_stats(run_dir, _stats(3))
    assert [row["seq"] for row in tailer.read()] == [3]
    assert tailer.offset == stats_path.stat().st_size > first_offset
    assert tailer.read() == []


def test_half_written_last_line_is_ignored_then_returned(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    stats_path = run_dir / "stats.jsonl"
    _append_stats(run_dir, _stats(1))
    second = json.dumps(_stats(2))
    _append(stats_path, second[:15])  # torn write: no newline yet

    tailer = experiment_store.StatsTailer(run_dir)
    assert [row["seq"] for row in tailer.read()] == [1]

    _append(stats_path, second[15:] + "\n")
    assert [row["seq"] for row in tailer.read()] == [2]


def test_invalid_json_line_is_skipped_not_fatal(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    stats_path = run_dir / "stats.jsonl"
    _append_stats(run_dir, _stats(1))
    # Corrupt but newline-terminated: skipped, never fatal.
    _append(stats_path, '{"seq": 2, "torn\n', "\n")
    _append_stats(run_dir, _stats(3))

    assert [row["seq"] for row in
            experiment_store.read_stats_since(run_dir, 0)] == [1, 3]


def test_no_stats_file_yet_is_an_empty_read(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    (run_dir / "stats.jsonl").unlink()

    assert experiment_store.read_stats_since(run_dir, 0) == []
    assert experiment_store.StatsTailer(run_dir).read() == []


# --- Read-only contract -----------------------------------------------------

def test_store_never_writes_to_run_dirs(tmp_path):
    run_dir = _run(tmp_path, "run-1")
    _append_stats(run_dir, _stats(1), _stats(2))
    before = _snapshot(run_dir)

    assert experiment_store.list_runs(tmp_path)
    assert experiment_store.read_run(run_dir) is not None
    experiment_store.read_stats_since(run_dir, 0)
    tailer = experiment_store.StatsTailer(run_dir)
    tailer.read()
    tailer.read()

    assert _snapshot(run_dir) == before
