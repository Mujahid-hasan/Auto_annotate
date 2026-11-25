from dashboard import config
from dashboard.state import (lock_snapshot, parse_gpu_csv, server_snapshot,
                             task_snapshot, progress_snapshot, read_jsonl)

GPU_CSV = """index, memory.used [MiB]
0, 4 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3308 MiB
"""


def test_lock_snapshot(tmp_path):
    lock = tmp_path / ".runner.lock"
    owner = tmp_path / ".runner.lock.owner.json"
    owner.write_text('{"pid": 27136, "started": "2026-11-24T00:00:00+00:00"}')
    lock.write_bytes(b"\0")
    free = lock_snapshot(lock, owner, probe=lambda p: True)
    held = lock_snapshot(lock, owner, probe=lambda p: False)
    assert free["state"] == "free"
    assert held["state"] == "held"
    assert held["owner"]["pid"] == 27136


def test_parse_gpu_csv():
    rows = parse_gpu_csv(GPU_CSV)
    assert [r["index"] for r in rows] == [0, 1, 2, 3, 4, 5]
    assert rows[5]["mib"] == 3308
    assert rows[0]["forbidden"] is True
    assert rows[1]["ours"] is True


def test_server_snapshot_injectable():
    assert server_snapshot(lambda url: True, config.SERVER_URL)["healthy"] is True
    assert server_snapshot(lambda url: False, config.SERVER_URL)["healthy"] is False


def test_task_snapshot_injectable():
    query = lambda name: {"annotate_full": "Ready", "annotate_verify150": "Running"}[name]
    snap = task_snapshot(query, config.TASKS)
    assert snap["annotate_full"]["state"] == "Ready"
    assert snap["annotate_verify150"]["state"] == "Running"


def test_progress_and_null_tail(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows = [
        {"ts": "2026-11-24T00:00:00+00:00", "prompt_tokens": 100, "latency_s": 1.0,
         "tile_status": {"ok": 40}, "n_slices": 40},
        {"ts": "2026-11-24T00:01:00+00:00", "prompt_tokens": 200, "latency_s": 2.0,
         "tile_status": {"ok": 40}, "n_slices": 40},
    ]
    path.write_text("\n".join(__import__("json").dumps(r) for r in rows) + "\n" + "\0" * 8)
    loaded = read_jsonl(path)
    assert len(loaded) == 2
    snap = progress_snapshot(loaded, planned=4, now_ts="2026-11-24T00:20:00+00:00")
    assert snap["done"] == 2
    assert snap["planned"] == 4
    assert snap["tokens"] == 300
    assert snap["complete_tiles"] == 80
    assert snap["stalled"] is True
