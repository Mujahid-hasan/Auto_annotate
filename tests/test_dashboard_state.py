import json
import os
from datetime import datetime, timezone

import pytest

from dashboard import config
from dashboard.state import (PROBE_TIMEOUT_S, ServerProbe, _http_ok, active_job,
                             lock_snapshot, parse_gpu_csv, server_snapshot,
                             task_snapshot, progress_snapshot, progress_from_file,
                             read_jsonl)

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


def test_progress_snapshot_latency_eta_and_tiles():
    rows = [
        {"ts": "2026-11-25T00:00:00+00:00", "prompt_tokens": 100, "completion_tokens": 10,
         "latency_s": 1.0, "n_bad_status": 0, "n_slices": 40,
         "tile_status": {"ok": 38, "empty": 2}, "bad_replies": []},
        {"ts": "2026-11-25T00:01:00+00:00", "prompt_tokens": 200, "completion_tokens": 20,
         "latency_s": 3.0, "n_bad_status": 1, "n_slices": 40,
         "tile_status": {"ok": 40}, "bad_replies": [{"tile": [1, 2]}],
         "image": "f2.jpg"},
    ]
    snap = progress_snapshot(rows, planned=4, now_ts="2026-11-25T00:01:00+00:00")
    assert snap["tokens"] == 330
    assert snap["latency_p50"] == 2.0
    assert snap["latency_p95"] == 2.9
    assert snap["latency_max"] == 3.0
    assert snap["errors"] == 1
    assert snap["quarantine"] == 1
    assert snap["tiles_ok"] == 78
    assert snap["tiles_expected"] == 80
    assert snap["complete_tiles"] == 80
    assert snap["tiles_balanced"] is True
    assert snap["tokens_per_s"] == 5.5
    assert snap["eta_s"] == 60.0
    # Plan rule #5 / observation #56: the plan's `last_frame == 2` came from a
    # fixture with no `image` key; the real image identifier is reported instead.
    assert snap["last_frame"] == "f2.jpg"


def test_progress_from_file_uses_mtime_when_rows_have_no_ts(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text(json.dumps({"image": "f1.jpg", "n_slices": 2, "prompt_tokens": 50,
                                "tile_status": {"ok": 2}}) + "\n", encoding="utf-8")
    mtime = datetime(2026, 11, 24, 0, 0, 0, tzinfo=timezone.utc)
    os.utime(path, (mtime.timestamp(), mtime.timestamp()))
    snap = progress_from_file(path, planned=10, now_ts="2026-11-24T01:00:00+00:00")
    assert snap["source"] == str(path)
    assert snap["done"] == 1
    assert snap["tokens"] == 50
    assert snap["tokens_per_s"] is None
    assert snap["eta_s"] is None
    assert snap["rate_basis"].startswith("file mtime")
    assert snap["last_write"] == mtime.isoformat()
    assert snap["stalled"] is True


def test_progress_snapshot_unbalanced_tiles():
    rows = [{"ts": "2026-11-25T00:00:00+00:00", "n_slices": 40,
             "tile_status": {"ok": 38}, "prompt_tokens": 10, "latency_s": 1.0}]
    snap = progress_snapshot(rows, planned=1, now_ts="2026-11-25T00:00:00+00:00")
    assert snap["complete_tiles"] == 38
    assert snap["tiles_ok"] == 38
    assert snap["tiles_expected"] == 40
    assert snap["tiles_balanced"] is False


@pytest.mark.parametrize("bad_row", [
    {"prompt_tokens": "abc"},
    {"latency_s": "slow"},
    {"tile_status": [1, 2]},
    {"tile_status": {"ok": "38"}},
    {"bad_replies": 5},
])
def test_progress_snapshot_tolerates_malformed_rows(bad_row):
    good = {"ts": "2026-11-25T00:00:00+00:00", "prompt_tokens": 100,
            "completion_tokens": 50, "latency_s": 1.5, "n_bad_status": 1,
            "n_slices": 42, "tile_status": {"ok": 40, "empty": 2},
            "bad_replies": [{"tile": 1}]}
    snap = progress_snapshot([good, bad_row], planned=2,
                             now_ts="2026-11-25T00:00:00+00:00")
    assert snap["tokens"] == 150
    assert snap["latency_p50"] == 1.5
    assert snap["errors"] == 1
    assert snap["quarantine"] == 1
    assert snap["tiles_ok"] >= 40


def test_progress_from_file_real_row_shape_has_no_timing(tmp_path):
    path = tmp_path / "rows.jsonl"
    row = {"image": "f1.jpg", "n_slices": 40, "prompt_tokens": 1200,
           "tile_status": {"ok": 40}, "n_bad_status": 0, "bad_replies": []}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    snap = progress_from_file(path, planned=10)
    assert snap["done"] == 1
    assert snap["tokens"] == 1200
    assert snap["latency_p50"] is None
    assert snap["tokens_per_s"] is None
    assert snap["eta_s"] is None
    assert snap["rate_basis"].startswith("file mtime")


def test_progress_from_file_naive_timestamps_are_utc(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows = [
        {"ts": "2026-11-25T00:00:00", "prompt_tokens": 120, "completion_tokens": 40,
         "latency_s": 1.0},
        {"ts": "2026-11-25T00:01:00", "prompt_tokens": 120, "completion_tokens": 40,
         "latency_s": 3.0},
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    snap = progress_from_file(path, planned=4, now_ts="2026-11-25T00:01:00+00:00")
    assert snap["stalled"] is False
    assert snap["tokens_per_s"] == 5.33
    assert snap["eta_s"] == 60.0
    assert snap["rate_basis"] == "row timestamps"


def test_progress_snapshot_mixed_naive_and_aware_timestamps():
    rows = [
        {"ts": "2026-11-25T00:00:00", "prompt_tokens": 100, "latency_s": 1.0},
        {"ts": "2026-11-25T00:01:00+00:00", "prompt_tokens": 200, "latency_s": 2.0},
    ]
    snap = progress_snapshot(rows, planned=4, now_ts="2026-11-25T00:01:00+00:00")
    assert snap["stalled"] is False
    assert snap["tokens_per_s"] == 5.0
    assert snap["eta_s"] == 60.0


from dashboard.state import extract_gpu_csv, gpu_snapshot, write_gpu_snapshot

STDOUT = """=== GPU snapshot: one read-only SSH connection ===
0, 446 MiB
1, 8 MiB
2, 6 MiB
3, 4 MiB
4, 4420 MiB
5, 4046 MiB
== end ==
"""


def test_extract_gpu_csv_and_write_snapshot(tmp_path):
    csv_text = extract_gpu_csv(STDOUT)
    assert csv_text.startswith("0, 446 MiB")
    assert "=== GPU" not in csv_text
    path = tmp_path / "state.json"
    gpu = write_gpu_snapshot(STDOUT, path, now_ts="2026-11-25T00:00:00+00:00")
    assert gpu["ts"] == "2026-11-25T00:00:00+00:00"
    assert gpu["source"] == "gpu_status action"
    assert not (tmp_path / "state.json.tmp").exists()
    snap = gpu_snapshot(path)
    assert [r["index"] for r in snap["gpus"]] == [0, 1, 2, 3, 4, 5]
    assert snap["gpus"][5]["forbidden"] is True
    assert snap["age_s"] is not None


@pytest.mark.parametrize("payload", ["[]", "42", '"scalar"', "null"])
def test_gpu_snapshot_tolerates_non_dict_state(tmp_path, payload):
    # A malformed state.json must fail closed like a missing file, never raise.
    path = tmp_path / "state.json"
    path.write_text(payload, encoding="utf-8")
    assert gpu_snapshot(path) == {"ts": None, "gpus": [], "age_s": None}


@pytest.mark.parametrize("gpu_value", ['"oops"', "[1, 2]", "42"])
def test_gpu_snapshot_tolerates_non_dict_gpu_value(tmp_path, gpu_value):
    # A dict state.json whose "gpu" value is not a dict must also fail closed.
    path = tmp_path / "state.json"
    path.write_text('{"gpu": ' + gpu_value + "}", encoding="utf-8")
    assert gpu_snapshot(path) == {"ts": None, "gpus": [], "age_s": None}


def test_write_gpu_snapshot_refuses_empty_stdout(tmp_path):
    try:
        write_gpu_snapshot("no gpu rows here", tmp_path / "state.json")
    except ValueError as exc:
        assert "nvidia-smi" in str(exc)
    else:
        raise AssertionError("empty nvidia-smi stdout must be refused")


def test_active_job_idle_despite_scheduled_task_ready():
    # 'Ready' only means the Windows task exists; a free lock + stale progress
    # must still render idle, never a fake running state.
    job = active_job(lock={"state": "free"},
                     tasks={"annotate_full": {"state": "Ready"}},
                     progress={"done": 307, "planned": 680, "stalled": True,
                               "last_write": "2026-11-29T00:00:00+00:00"},
                     now_ts="2026-11-29T01:00:00+00:00")
    assert job["state"] == "idle"
    assert job["text"] == "Idle — no job running"
    assert job["stats"] is None


def test_active_job_running_from_lock_with_real_stats():
    job = active_job(lock={"state": "held", "owner": {"pid": 7}},
                     progress={"done": 12, "planned": 680, "stalled": False,
                               "tokens_per_s": 5.5, "eta_s": 60.0,
                               "latency_p50": 2.0, "latency_p95": 2.9,
                               "tiles_ok": 480, "tiles_expected": 480,
                               "errors": 1,
                               "last_write": "2026-11-29T00:01:00+00:00"},
                     now_ts="2026-11-29T00:01:10+00:00")
    assert job["state"] == "running"
    assert job["stats"]["frames_done"] == 12
    assert job["stats"]["frames_planned"] == 680
    assert job["stats"]["tokens_per_s"] == 5.5
    assert job["stats"]["latency_p95"] == 2.9
    assert job["stats"]["errors"] == 1
    assert job["stats"]["last_update"] == "2026-11-29T00:01:00+00:00"


def test_active_job_running_from_fresh_progress_without_lock():
    job = active_job(lock={"state": "free"},
                     progress={"done": 3, "planned": 10, "stalled": False,
                               "last_write": "2026-11-29T00:01:00+00:00"},
                     now_ts="2026-11-29T00:01:05+00:00")
    assert job["state"] == "running"
    assert job["stats"]["tokens_per_s"] is None  # unmeasured stays null


# --- the cached server probe (slice 8) ---------------------------------------

PROBE_NOW = "2026-12-10T08:00:00+00:00"


def test_server_probe_never_guesses_before_the_first_answer():
    calls = []
    probe = ServerProbe(probe=lambda url: calls.append(url) or True,
                        spawn=lambda fn: fn(), now=lambda: PROBE_NOW)
    snap = probe.check("http://vllm", now_ts=PROBE_NOW)
    assert snap == {"healthy": None, "checked_at": None, "age_s": None,
                    "stale": True}
    assert calls == ["http://vllm"]  # exactly one bounded probe was started


def test_server_probe_serves_the_answer_within_the_ttl():
    calls = []
    probe = ServerProbe(probe=lambda url: calls.append(url) or True,
                        spawn=lambda fn: fn(), now=lambda: PROBE_NOW)
    probe.check("http://vllm", now_ts=PROBE_NOW)
    snap = probe.check("http://vllm", now_ts=PROBE_NOW)
    assert snap == {"healthy": True, "checked_at": PROBE_NOW, "age_s": 0.0,
                    "stale": False}
    assert calls == ["http://vllm"]  # no second probe inside the ttl


def test_server_probe_marks_an_old_answer_stale_and_refreshes_once():
    clock = {"now": PROBE_NOW}
    queued = []
    probe = ServerProbe(probe=lambda url: True, ttl=15.0,
                        spawn=queued.append, now=lambda: clock["now"])
    assert probe.check("http://vllm")["healthy"] is None
    assert len(queued) == 1
    queued.pop()()
    assert probe.check("http://vllm")["healthy"] is True

    clock["now"] = "2026-12-10T08:01:00+00:00"
    stale = probe.check("http://vllm")
    assert stale["healthy"] is True       # the old answer is still shown ...
    assert stale["stale"] is True         # ... but labelled
    assert stale["age_s"] == 60.0
    assert len(queued) == 1               # one refresh queued
    assert probe.check("http://vllm")["stale"] is True
    assert len(queued) == 1               # nothing queued while it is in flight


def test_server_probe_keeps_urls_apart():
    probe = ServerProbe(probe=lambda url: url.endswith(":9013"),
                        spawn=lambda fn: fn(), now=lambda: PROBE_NOW)
    probe.check("http://a:9013", now_ts=PROBE_NOW)
    probe.check("http://b:9014", now_ts=PROBE_NOW)
    assert probe.check("http://a:9013", now_ts=PROBE_NOW)["healthy"] is True
    assert probe.check("http://b:9014", now_ts=PROBE_NOW)["healthy"] is False


def test_server_probe_a_raising_probe_is_not_an_answer():
    def broken(url):
        raise OSError("probe crashed")
    probe = ServerProbe(probe=broken, spawn=lambda fn: fn(), now=lambda: PROBE_NOW)
    assert probe.check("http://vllm", now_ts=PROBE_NOW)["healthy"] is None
    assert probe.check("http://vllm", now_ts=PROBE_NOW)["healthy"] is None


def test_server_probe_survives_a_spawn_failure():
    def broken_spawn(fn):
        raise RuntimeError("cannot start a thread")
    probe = ServerProbe(probe=lambda url: True, spawn=broken_spawn,
                        now=lambda: PROBE_NOW)
    assert probe.check("http://vllm", now_ts=PROBE_NOW)["healthy"] is None
    # The URL is not wedged: the next read may start a refresh again.
    probe._spawn = lambda fn: fn()
    probe.check("http://vllm", now_ts=PROBE_NOW)  # refresh runs inline
    assert probe.check("http://vllm", now_ts=PROBE_NOW)["healthy"] is True


def test_server_snapshot_injected_probe_reports_age_fields():
    snap = server_snapshot(lambda url: False, "http://vllm", now_ts=PROBE_NOW)
    assert snap == {"url": "http://vllm", "port": config.SERVER_PORT,
                    "healthy": False, "checked_at": PROBE_NOW,
                    "age_s": 0.0, "stale": False}


def test_server_snapshot_reads_the_shared_cache():
    cache = ServerProbe(probe=lambda url: True, spawn=lambda fn: fn(),
                        now=lambda: PROBE_NOW)
    cache.check("http://vllm", now_ts=PROBE_NOW)  # warm it once
    snap = server_snapshot(url="http://vllm", cache=cache, now_ts=PROBE_NOW)
    assert snap["healthy"] is True and snap["stale"] is False
    assert snap["checked_at"] == PROBE_NOW and snap["age_s"] == 0.0


def test_http_ok_probe_uses_the_short_timeout(monkeypatch):
    import urllib.request

    seen = {}

    def fake_urlopen(url, timeout=None):
        seen.update(url=url, timeout=timeout)
        raise OSError("unreachable")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert _http_ok("http://vllm:9013") is False
    assert seen == {"url": "http://vllm:9013/health",
                    "timeout": PROBE_TIMEOUT_S}
    assert PROBE_TIMEOUT_S <= 0.3  # a down host cannot hold a request for long

