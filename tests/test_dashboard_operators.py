"""Hermetic tests for host registry, GPU history and selection policy."""

import json

import pytest

from dashboard import config, operators

CSV3 = """index, memory.used [MiB], utilization.gpu [%]
0, 1 MiB, 0 %
1, 22446 MiB, 100 %
"""
CSV2 = "0, 4 MiB\n1, 4 MiB\n5, 3308 MiB\n"


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(operators.config, "GPU_HISTORY_PATH", tmp_path / "gpu_history.jsonl")
    monkeypatch.setattr(operators.config, "OPERATOR_STATE_PATH", tmp_path / "operator_state.json")
    monkeypatch.setattr(operators.config, "EVENTS_PATH", tmp_path / "events.jsonl")
    return tmp_path


def test_host_registry_uses_owner_names_and_measured_inventory():
    assert list(operators.HOSTS) == ["megabeast", "bigbeast"]
    assert operators.HOSTS["megabeast"]["address"] == "192.168.55.23"
    assert operators.HOSTS["megabeast"]["gpu_indices"] == (0, 1, 2, 3, 4, 5)
    assert operators.HOSTS["bigbeast"]["address"] == "192.168.55.22"
    assert operators.HOSTS["bigbeast"]["gpu_indices"] == (0, 1)
    assert "2026-11-27" in operators.HOSTS["bigbeast"]["inventory_source"]


def test_parse_gpu_sample_keeps_util_and_timestamp(paths):
    sample = operators.parse_gpu_sample(CSV3, "bigbeast",
                                        now_ts="2026-11-29T00:00:00+00:00")
    assert sample["ts"] == "2026-11-29T00:00:00+00:00"
    assert [g["index"] for g in sample["gpus"]] == [0, 1]
    assert sample["gpus"][0] == {"index": 0, "mib": 1, "util_pct": 0}
    assert sample["gpus"][1]["util_pct"] == 100
    assert operators.history("bigbeast") == [sample]


def test_legacy_two_column_csv_keeps_null_util(paths):
    sample = operators.parse_gpu_sample(CSV2, "megabeast")
    assert sample["gpus"][0]["util_pct"] is None
    assert sample["gpus"][2] == {"index": 5, "mib": 3308, "util_pct": None}


def test_empty_stdout_is_refused_and_writes_no_sample(paths):
    with pytest.raises(ValueError, match="nvidia-smi"):
        operators.parse_gpu_sample("nothing here", "megabeast")
    assert operators.history() == []


def test_history_prunes_but_every_row_keeps_its_timestamp(paths):
    for i in range(5):
        operators.parse_gpu_sample(CSV2, "megabeast",
                                   now_ts=f"2026-11-29T00:0{i}:00+00:00",
                                   limit=3)
    rows = operators.history("megabeast")
    assert len(rows) == 3
    assert [r["ts"] for r in rows] == [f"2026-11-29T00:0{i}:00+00:00"
                                       for i in (2, 3, 4)]


def test_failed_probe_is_recorded_honestly(paths):
    operators.record_failure("bigbeast", "ssh failed")
    sample = operators.latest_sample("bigbeast")
    assert sample["gpus"] == [] and "ssh failed" in sample["error"]
    assert sample["ts"]


def test_hosts_snapshot_marks_stale_and_disconnected(paths):
    snap = operators.hosts_snapshot(now_ts="2026-11-29T00:00:00+00:00")
    assert [h["name"] for h in snap] == ["megabeast", "bigbeast"]
    assert all(not h["connected"] for h in snap)
    assert all(h["stale"] for h in snap)
    operators.parse_gpu_sample(CSV2, "megabeast",
                               now_ts="2026-11-29T00:00:00+00:00")
    snap = operators.hosts_snapshot(now_ts="2026-11-29T00:00:10+00:00")
    assert snap[0]["stale"] is False and snap[0]["sample_age_s"] == 10.0
    assert snap[1]["stale"] is True


def test_connect_disconnect_validate_hosts(paths):
    assert operators.connect("bigbeast")[1]["connected"] is True
    assert operators.disconnect()[1]["connected"] is False
    with pytest.raises(ValueError, match="unknown host"):
        operators.connect("not-a-host")


def test_gpu_zero_and_five_are_selectable_when_free(paths):
    operators.parse_gpu_sample("0, 4 MiB\n1, 4 MiB\n5, 4 MiB\n", "megabeast")
    for index in (0, 5):
        result = operators.select_gpu("megabeast", index)
        assert result == {"host": "megabeast", "index": index, "occupied": False}


def test_occupied_gpu_requires_explicit_confirm(paths):
    operators.parse_gpu_sample(CSV3, "bigbeast")
    with pytest.raises(operators.OccupiedGpuError, match="Confirm required"):
        operators.select_gpu("bigbeast", 1)
    assert operators._load_state()["selected"] is None
    assert operators.select_gpu("bigbeast", 1, confirm=True)["occupied"] is True
    assert operators._load_state()["selected"] == {"host": "bigbeast", "index": 1}


def test_select_rejects_inventory_outlier(paths):
    with pytest.raises(ValueError, match="measured inventory"):
        operators.select_gpu("bigbeast", 5)


def test_recent_runs_capped_at_three_and_timestamped(paths):
    for action in ("start_annotate", "gpu_select", "stop_annotate", "cancel",
                   "launch_gpu"):
        operators.append_event(paths / "events.jsonl", {"action": action,
                                                        "result": "ok"})
    runs = operators.recent_runs()
    assert [r["action"] for r in runs] == ["stop_annotate", "cancel", "launch_gpu"]
    assert all(r["ts"] and r["href"] == "/controls" for r in runs)


def test_attention_only_when_true(paths):
    operators.parse_gpu_sample(CSV2, "megabeast",
                               now_ts="2026-11-29T00:00:00+00:00")
    hosts = operators.hosts_snapshot(now_ts="2026-11-29T00:00:10+00:00")
    job = {"state": "idle", "text": "Idle — no job running"}
    assert operators.attention_line(job, hosts)["text"].startswith("No host")
    operators.connect("megabeast")
    hosts = operators.hosts_snapshot(now_ts="2026-11-29T00:00:10+00:00")
    assert operators.attention_line(job, hosts) is None
    stalled = {"state": "running", "stalled": True}
    assert "stalled" in operators.attention_line(stalled, hosts)["text"]
