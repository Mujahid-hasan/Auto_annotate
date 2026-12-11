"""Hermetic tests for host registry, GPU history and selection policy."""

import json

import pytest

from dashboard import config, operators

CSV3 = """index, memory.used [MiB], utilization.gpu [%]
0, 1 MiB, 0 %
1, 22446 MiB, 100 %
"""
CSV2 = "0, 4 MiB\n1, 4 MiB\n5, 3308 MiB\n"
CSV8 = ("0, NVIDIA RTX A5000, 24564 MiB, 1 MiB, 0 %, 2 %, 24.15 W, 32 C\n"
        "1, NVIDIA RTX A5000, 24564 MiB, 22446 MiB, 100 %, 95 %, 145.60 W, N/A\n"
        "2, NVIDIA RTX A5000, N/A, N/A, N/A, N/A, N/A, N/A\n")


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
    assert sample["gpus"][0]["mib"] == 1 and sample["gpus"][0]["util_pct"] == 0
    assert sample["gpus"][0]["used_mib"] == 1
    assert sample["gpus"][0]["total_mib"] is None
    assert sample["gpus"][0]["util_mem_pct"] is None
    assert sample["gpus"][1]["util_pct"] == 100
    assert operators.history("bigbeast") == [sample]


def test_full_hardware_csv_names_gpu_and_keeps_na_null(paths):
    sample = operators.parse_gpu_sample(CSV8, "megabeast",
                                        now_ts="2026-12-07T00:00:00+00:00")
    assert sample["host"] == "megabeast"
    zero, one, two = sample["gpus"]
    assert zero["name"] == "NVIDIA RTX A5000"
    assert zero["total_mib"] == 24564 and zero["used_mib"] == 1
    assert zero["mib"] == 1 and zero["util_pct"] == 0
    assert zero["util_mem_pct"] == 2 and zero["power_w"] == 24.15
    assert zero["temp_c"] == 32
    assert one["used_mib"] == 22446 and one["util_mem_pct"] == 95
    assert one["power_w"] == 145.6 and one["temp_c"] is None
    # An all-N/A row keeps every measured field null; nothing is invented.
    assert two["total_mib"] is None and two["used_mib"] is None
    assert two["mib"] is None and two["util_pct"] is None
    assert two["util_mem_pct"] is None and two["power_w"] is None
    assert two["temp_c"] is None
    assert "N/A" not in json.dumps(sample)


def test_implausible_samples_are_refused_at_parse_time(paths):
    bad_util = ("0, NVIDIA RTX 4000 Ada, 20475 MiB, 4 MiB, 20475 %, 0 %, 11 W, 36\n")
    with pytest.raises(ValueError, match="implausible"):
        operators.parse_gpu_sample(bad_util, "megabeast")
    bad_used = ("0, NVIDIA RTX 4000 Ada, 100 MiB, 200 MiB, 0 %, 0 %, 11 W, 36\n")
    with pytest.raises(ValueError, match="implausible"):
        operators.parse_gpu_sample(bad_used, "megabeast")
    name_in_numeric_slot = ("0, NVIDIA RTX 4000 Ada, NVIDIA RTX 4000 Ada, "
                            "4 MiB, 0 %, 0 %, 11 W, 36\n")
    with pytest.raises(ValueError, match="non-numeric"):
        operators.parse_gpu_sample(name_in_numeric_slot, "megabeast")
    assert operators.history() == []


def test_bad_legacy_lines_are_ignored_without_rewriting_the_file(paths):
    bad = {"ts": "2026-12-07T08:34:03+00:00", "host": "megabeast",
           "gpus": [{"index": 0, "mib": 4000, "util_pct": 20475}]}
    good = {"ts": "2026-12-07T08:34:04+00:00", "host": "megabeast",
            "gpus": [{"index": 0, "mib": 4, "util_pct": 0,
                      "name": "NVIDIA RTX 4000 Ada", "total_mib": 20475,
                      "used_mib": 4, "util_mem_pct": 0, "power_w": 11.95,
                      "temp_c": 36}]}
    path = paths / "gpu_history.jsonl"
    path.write_text(json.dumps(bad) + "\n" + json.dumps(good) + "\n", encoding="utf-8")
    assert operators.read_samples() == [good]
    assert operators.latest_sample("megabeast") == good
    operators.append_sample({"ts": "2026-12-07T08:34:05+00:00",
                             "host": "megabeast", "gpus": good["gpus"]})
    # The malformed owner line is still present: nothing rewritten or deleted.
    stored = operators._read_rows()
    assert len(stored) == 3
    assert any(row["ts"] == bad["ts"] and row["gpus"] == bad["gpus"]
               for row in stored)


def test_occupancy_uses_memory_and_both_utilisation_channels():
    assert operators.is_occupied({"used_mib": 300}) is True
    assert operators.is_occupied({"mib": 4, "util_mem_pct": 95}) is True
    assert operators.is_occupied({"mib": 4, "util_pct": 0,
                                  "util_mem_pct": 0}) is False
    assert operators.is_occupied({"mib": None, "util_pct": None}) is False


def test_legacy_two_column_csv_keeps_null_util(paths):
    sample = operators.parse_gpu_sample(CSV2, "megabeast")
    assert sample["gpus"][0]["util_pct"] is None
    assert sample["gpus"][2]["index"] == 5 and sample["gpus"][2]["mib"] == 3308
    assert sample["gpus"][2]["util_pct"] is None
    assert sample["gpus"][2]["name"] is None
    assert sample["gpus"][2]["power_w"] is None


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


def test_both_hosts_can_be_connected_and_one_disconnected(paths):
    operators.connect("megabeast")
    operators.connect("bigbeast")
    snapshot = operators.hosts_snapshot()
    assert [h["connected"] for h in snapshot] == [True, True]
    assert operators._load_state()["connected"] == ["megabeast", "bigbeast"]
    # Reconnecting one host never overwrites the other.
    operators.connect("megabeast")
    assert operators._load_state()["connected"] == ["megabeast", "bigbeast"]
    operators.disconnect("bigbeast")
    snapshot = operators.hosts_snapshot()
    assert [h["connected"] for h in snapshot] == [True, False]
    assert operators._load_state()["connected"] == ["megabeast"]
    operators.disconnect()
    assert all(not h["connected"] for h in operators.hosts_snapshot())


def test_legacy_single_host_state_is_migrated_on_read(paths):
    legacy = paths / "operator_state.json"
    legacy.write_text(json.dumps({"connected": "megabeast",
                                  "selected": {"host": "megabeast", "index": 1}}),
                      encoding="utf-8")
    assert operators._load_state()["connected"] == ["megabeast"]
    operators.connect("bigbeast")
    # The legacy file is now a set: both hosts stay connected.
    assert operators._load_state()["connected"] == ["megabeast", "bigbeast"]
    assert operators._load_state()["selected"] == {"host": "megabeast", "index": 1}


def test_attention_checks_every_connected_host(paths):
    operators.parse_gpu_sample(CSV2, "megabeast",
                               now_ts="2026-11-29T00:00:00+00:00")
    operators.parse_gpu_sample(CSV2, "bigbeast",
                               now_ts="2026-11-28T23:48:00+00:00")
    operators.connect("megabeast")
    operators.connect("bigbeast")
    # Fresh first host, stale second host: the stale one still gets attention.
    hosts = operators.hosts_snapshot(now_ts="2026-11-29T00:00:10+00:00")
    attention = operators.attention_line({"state": "idle"}, hosts)
    assert attention and "bigbeast" in attention["text"]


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


def test_recent_runs_reads_the_executed_event_shape(paths):
    events = paths / "events.jsonl"
    operators.append_event(events, {"action": "preview", "target": "start_annotate"})
    operators.append_event(events, {"action": "execute", "target": "start_annotate",
                                    "result": "ok"})
    operators.append_event(events, {"action": "execute",
                                    "target": "gpu_status_megabeast",
                                    "result": "ok"})
    operators.append_event(events, {"action": "execute", "target": "cancel",
                                    "result": "failed"})
    runs = operators.recent_runs()
    assert [r["action"] for r in runs] == ["start_annotate", "cancel"]
    assert [r["result"] for r in runs] == ["ok", "failed"]


def test_attention_actions_never_point_at_the_removed_widget(paths):
    assert operators.attention_line({"state": "idle"}, [])["action"] == "/compute"
    operators.parse_gpu_sample(CSV3, "bigbeast")
    operators.connect("bigbeast")
    operators.select_gpu("bigbeast", 1, confirm=True)
    attention = operators.attention_line({"state": "idle"}, operators.hosts_snapshot())
    assert "occupied" in attention["text"]
    assert attention["action"] == "/compute"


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


def test_legacy_state_file_loads_and_reads_never_rewrite_it(paths):
    state_path = paths / "operator_state.json"
    state_path.write_text(json.dumps({"connected": ["megabeast"]}), encoding="utf-8")
    before = state_path.read_bytes()
    snapshot = operators.hosts_snapshot(state_path=state_path,
                                       history_path=paths / "gpu_history.jsonl")
    assert [h["id"] for h in snapshot if h["connected"]] == ["megabeast"]
    assert state_path.read_bytes() == before


def test_connect_preserves_the_ssh_fallback_state(paths):
    state_path = paths / "operator_state.json"
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-12-10T00:00:00+00:00",
                                 state_path=state_path)
    operators.connect("megabeast", state_path=state_path,
                      history_path=paths / "gpu_history.jsonl",
                      events_path=paths / "events.jsonl")
    saved = json.loads(state_path.read_text(encoding="utf-8"))
    assert saved["ssh_fallback"]["megabeast"]["failures"] == 1
    assert saved["connected"] == ["megabeast"]

def test_ssh_cooldown_starts_at_double_the_base_and_names_the_retry(paths):
    state_path = paths / "operator_state.json"
    assert operators.ssh_sample_allowed("megabeast", state_path=state_path) == (True, None)
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-12-10T00:00:00+00:00",
                                 state_path=state_path)
    allowed, retry_at = operators.ssh_sample_allowed(
        "megabeast", now_ts="2026-12-10T00:05:00+00:00", state_path=state_path)
    assert allowed is False
    assert retry_at == "2026-12-10T00:20:00+00:00"  # 10 min base * 2^1


def test_ssh_backoff_doubles_and_caps_at_two_hours(paths):
    state_path = paths / "operator_state.json"
    stamp = "2026-12-10T00:00:00+00:00"
    expected = {1: 1200, 2: 2400, 3: 4800, 4: 7200, 5: 7200}
    for failures in range(1, 6):
        operators.record_ssh_attempt("megabeast", False, now_ts=stamp,
                                     state_path=state_path)
        allowed, retry_at = operators.ssh_sample_allowed(
            "megabeast", now_ts="2026-12-10T00:00:01+00:00", state_path=state_path)
        assert allowed is False
        window = (operators._parse_ts(retry_at).timestamp()
                  - operators._parse_ts(stamp).timestamp())
        assert window == expected[failures]


def test_ssh_success_resets_the_backoff(paths):
    state_path = paths / "operator_state.json"
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-12-10T00:00:00+00:00",
                                 state_path=state_path)
    operators.record_ssh_attempt("megabeast", True,
                                 now_ts="2026-12-10T00:01:00+00:00",
                                 state_path=state_path)
    assert operators.ssh_sample_allowed(
        "megabeast", now_ts="2026-12-10T00:12:00+00:00",
        state_path=state_path) == (True, None)


def test_unknown_host_is_refused(paths):
    with pytest.raises(ValueError):
        operators.ssh_sample_allowed("evil-host", state_path=paths / "s.json")
    with pytest.raises(ValueError):
        operators.record_ssh_attempt("evil-host", False, state_path=paths / "s.json")


def test_failed_probe_keeps_the_last_measurement_with_its_age(paths):
    operators.parse_gpu_sample(CSV2, "megabeast",
                               now_ts="2026-11-29T00:00:00+00:00")
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-11-29T00:05:00+00:00")
    operators.append_sample({"ts": "2026-11-29T00:05:01+00:00",
                             "host": "megabeast", "gpus": [],
                             "error": "agent unreachable; SSH retry at 00:25 UTC",
                             "retry_at": "2026-11-29T00:25:00+00:00"})
    host = next(h for h in operators.hosts_snapshot(
        now_ts="2026-11-29T00:20:00+00:00") if h["id"] == "megabeast")
    assert host["probe_failed"] is True
    assert host["latest"]["gpus"] == []          # the probe really failed
    assert [g["index"] for g in host["last_measurement"]["gpus"]] == [0, 1, 5]
    assert host["sample_age_s"] == 1200.0        # age of the shown measurement
    assert host["probe_age_s"] == 899.0
    assert host["ssh_allowed"] is False
    assert host["ssh_retry_at"] == "2026-11-29T00:25:00+00:00"
    assert host["stale"] is True
    # bigbeast never measured anything: no invented rows, no retry label.
    other = next(h for h in operators.hosts_snapshot(
        now_ts="2026-11-29T00:20:00+00:00") if h["id"] == "bigbeast")
    assert other["last_measurement"] is None and other["probe_error"] is None
    assert other["ssh_retry_at"] is None


def test_a_reachable_probe_clears_the_retry_label_but_keeps_the_budget(paths):
    operators.parse_gpu_sample(CSV2, "megabeast",
                               now_ts="2026-11-29T00:00:00+00:00")
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-11-29T00:01:00+00:00")
    host = next(h for h in operators.hosts_snapshot(
        now_ts="2026-11-29T00:02:00+00:00") if h["id"] == "megabeast")
    assert host["probe_failed"] is False and host["probe_error"] is None
    assert host["ssh_allowed"] is False           # the cooldown still exists
    assert host["ssh_retry_at"] is None           # but only a failed probe shows it
    assert host["last_measurement"] == host["latest"]


def test_record_failure_keeps_retry_at_only_when_known(paths):
    plain = operators.record_failure("bigbeast", "agent unreachable")
    assert "retry_at" not in plain
    planned = operators.record_failure("bigbeast", "agent unreachable",
                                       retry_at="2026-11-29T00:25:00+00:00")
    assert planned["retry_at"] == "2026-11-29T00:25:00+00:00"
    assert operators.latest_measurement("bigbeast") is None

AGENT_BODY = {"ts": "2026-12-10T00:00:00+00:00", "hostname": "megabeast",
              "gpus": [{"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32}]}


def test_parse_agent_sample_stores_the_same_schema(paths):
    sample = operators.parse_agent_status(
        AGENT_BODY, "megabeast", now_ts="2026-12-10T00:00:01+00:00")
    assert sample["host"] == "megabeast"
    assert sample["ts"] == "2026-12-10T00:00:01+00:00"  # one clock: the store's
    assert sample["gpus"][0]["mib"] == 1                 # legacy field name kept
    assert operators.history("megabeast")[-1] == sample


def test_parse_agent_sample_keeps_only_the_measured_inventory(paths):
    body = {"gpus": [dict(AGENT_BODY["gpus"][0], index=9),
                     AGENT_BODY["gpus"][0]]}
    sample = operators.parse_agent_status(body, "megabeast")
    assert [g["index"] for g in sample["gpus"]] == [0]


def test_parse_agent_sample_rejects_bad_payloads(paths):
    for body in ([], {}, {"gpus": []}, {"gpus": "nope"},
                 {"gpus": [{"index": 0, "used_mib": -5}]},
                 {"gpus": [{"index": 0, "total_mib": 100, "used_mib": 200}]},
                 {"gpus": [{"index": 0, "util_pct": 150}]}):
        with pytest.raises(ValueError):
            operators.parse_agent_status(body, "megabeast")
    with pytest.raises(ValueError):
        operators.parse_agent_status(AGENT_BODY, "evil-host")
