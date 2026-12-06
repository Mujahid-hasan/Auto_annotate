"""Ticket 02 — runner safety: lock, resume bookkeeping, GPU-release lifecycle.

Deterministic seams only: PID liveness, OS lock ownership, earliest-reply dedupe,
nvidia-smi parsing/verdict, and the wrapper's finally-path reason classification.
The real server stop + nvidia-smi proof is a process-level demo (ticket file).
"""

import json
import os
import subprocess
import sys

import pytest

import run_safety as rs

SLEEPER = "import time; time.sleep(30)"
HOLDER = (
    "import sys, time; sys.path.insert(0, r'%s'); import run_safety as rs; "
    "rs.RunLock(r'%s').acquire(); print('HELD', flush=True); time.sleep(60)"
)


def _dead_pid(keep_reference=False):
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return (p.pid, p) if keep_reference else p.pid


def _start_holder(lock_path):
    p = subprocess.Popen([sys.executable, "-u", "-c",
                          HOLDER % (rs.REPO / "scripts", lock_path)],
                         stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "HELD"
    return p


# ---------------------------------------------------------------- pid liveness


def test_pid_alive_true_for_live_child():
    p = subprocess.Popen([sys.executable, "-c", SLEEPER])
    try:
        assert rs.pid_alive(p.pid) is True
    finally:
        p.terminate()
        p.wait()


def test_pid_alive_false_while_terminated_handle_is_still_open():
    # os.kill(pid, 0) is fooled by a terminated process whose handle is open;
    # this test fails unless the OpenProcess/GetExitCodeProcess path is used.
    pid, p = _dead_pid(keep_reference=True)  # keep the handle open on purpose
    assert p.poll() is not None
    assert rs.pid_alive(pid) is False


# ---------------------------------------------------------------- resume/dedupe


def test_completed_pairs_earliest_reply_wins_in_log_order():
    rows = [
        {"crop_id": "c1", "arm": "A", "reply": "first"},
        {"crop_id": "c1", "arm": "B", "reply": "only-b"},
        {"crop_id": "c1", "arm": "A", "reply": "second"},
        {"crop_id": "c2", "arm": "A", "reply": "only-c"},
    ]
    done, earliest, duplicates = rs.completed_pairs(rows)

    assert done == {("c1", "A"), ("c1", "B"), ("c2", "A")}
    assert [(r["crop_id"], r["arm"], r["reply"]) for r in earliest] == [
        ("c1", "A", "first"),
        ("c1", "B", "only-b"),
        ("c2", "A", "only-c"),
    ]
    assert duplicates == [rows[2]]


def test_read_log_tolerates_utf8_bom(tmp_path):
    # A log re-saved by a Windows editor may carry a BOM; it must still resume.
    log = tmp_path / "raw.jsonl"
    log.write_bytes(b"\xef\xbb\xbf" + json.dumps({"crop_id": "c1", "arm": "A"}).encode() + b"\n")

    assert rs.read_log(log) == [{"crop_id": "c1", "arm": "A"}]


def test_read_log_drops_unterminated_trailing_line(tmp_path):
    # A kill mid-write leaves a partial line; dropping it re-sends at most that pair.
    log = tmp_path / "raw.jsonl"
    log.write_text(json.dumps({"crop_id": "c1", "arm": "A"}) + "\n"
                   + '{"crop_id": "c2", "arm": "A", "rep', encoding="utf-8")

    assert rs.read_log(log) == [{"crop_id": "c1", "arm": "A"}]


def test_dedupe_log_keeps_earliest_and_quarantines_later(tmp_path):
    log = tmp_path / "raw.jsonl"
    rows = [
        {"crop_id": "c1", "arm": "A", "reply": "first"},
        {"crop_id": "c2", "arm": "A", "reply": "fine"},
        {"crop_id": "c1", "arm": "A", "reply": "second"},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    kept, quarantined = rs.dedupe_log(log, tmp_path / "runner.lock")
    assert (kept, quarantined) == (2, 1)

    rewritten = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [r["reply"] for r in rewritten] == ["first", "fine"]

    qpath = tmp_path / "raw.jsonl.duplicates.jsonl"
    quarantined_rows = [json.loads(line) for line in qpath.read_text(encoding="utf-8").splitlines()]
    assert quarantined_rows == [{"crop_id": "c1", "arm": "A", "reply": "second"}]
    assert not list(tmp_path.glob("*.tmp"))


def test_dedupe_log_is_noop_without_duplicates(tmp_path):
    log = tmp_path / "raw.jsonl"
    text = json.dumps({"crop_id": "c1", "arm": "A", "reply": "x"}) + "\n"
    log.write_text(text, encoding="utf-8")

    kept, quarantined = rs.dedupe_log(log, tmp_path / "runner.lock")
    assert (kept, quarantined) == (1, 0)
    assert log.read_text(encoding="utf-8") == text
    assert not (tmp_path / "raw.jsonl.duplicates.jsonl").exists()


def test_dedupe_refuses_while_a_runner_holds_the_lock(tmp_path):
    holder = _start_holder(tmp_path / "runner.lock")
    try:
        log = tmp_path / "raw.jsonl"
        log.write_text(json.dumps({"crop_id": "c1", "arm": "A"}) + "\n", encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            rs.dedupe_log(log, tmp_path / "runner.lock")
        assert "another runner holds the lock" in str(exc.value)
        assert log.read_text(encoding="utf-8")  # untouched
    finally:
        holder.terminate()
        holder.wait()


# ---------------------------------------------------------------- nvidia-smi

STOP_OUTPUT = """GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 314 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3936 MiB
"""


def test_extract_gpu_csv_handles_the_real_stop_output():
    csv_text = rs.extract_gpu_csv(STOP_OUTPUT)
    assert csv_text.startswith("index, memory.used [MiB]")
    assert "GPU_RELEASE_POLL" not in csv_text


def test_gpus_released_ok_ignores_miraz_gpus():
    ok, detail = rs.gpus_released(STOP_OUTPUT)
    assert ok is True
    assert "GPU 1: 4 MiB" in detail and "GPU 2: 4 MiB" in detail


def test_gpus_released_fails_when_a_release_gpu_is_busy():
    ok, detail = rs.gpus_released("index, memory.used [MiB]\n1, 4 MiB\n2, 22000 MiB\n")
    assert ok is False
    assert "2: 22000" in detail


def test_gpus_released_fails_when_a_release_gpu_is_missing():
    ok, detail = rs.gpus_released("index, memory.used [MiB]\n1, 4 MiB\n")
    assert ok is False
    assert "missing" in detail


def test_gpus_released_ceiling_is_tight():
    assert rs.gpus_released("1, 32 MiB\n2, 4 MiB\n")[0] is True
    assert rs.gpus_released("1, 33 MiB\n2, 4 MiB\n")[0] is False


def test_parse_gpu_csv_skips_unparsable_reading():
    # A [N/A] reading must not crash the check; the GPU counts as missing -> fail-closed.
    assert rs.parse_gpu_csv("index, memory.used [MiB]\n1, [N/A]\n2, 4 MiB\n") == {2: 4}


def test_release_fails_if_the_port_still_answers():
    ok, detail = rs.release_verdict(STOP_OUTPUT, port_still_open=True)
    assert ok is False
    assert "port 9013 still answering" in detail


# ---------------------------------------------------------------- lock


def test_lock_excludes_a_live_holder_process(tmp_path):
    holder = _start_holder(tmp_path / "runner.lock")
    try:
        with pytest.raises(SystemExit) as exc:
            rs.RunLock(tmp_path / "runner.lock").acquire()
        assert "another runner holds the lock" in str(exc.value)
        assert "pid" in str(exc.value)
    finally:
        holder.terminate()
        holder.wait()


def test_lock_is_free_after_the_holder_process_dies(tmp_path):
    # Crash case: no finally block, no unlink. The kernel drops the byte lock.
    holder = _start_holder(tmp_path / "runner.lock")
    holder.kill()
    holder.wait()

    lock = rs.RunLock(tmp_path / "runner.lock")
    lock.acquire()
    try:
        assert lock.held is True
    finally:
        lock.release()


def test_lock_release_allows_reacquire_and_keeps_the_file(tmp_path):
    path = tmp_path / "runner.lock"
    first = rs.RunLock(path).acquire()
    first.release()
    assert path.exists()  # never deleted: deleting a locked file is the race

    second = rs.RunLock(path)
    second.acquire()
    second.release()


def test_lock_state_reports_free_then_held(tmp_path):
    path = tmp_path / "runner.lock"
    assert rs.lock_state(path)[0] == "free"

    holder = _start_holder(path)
    try:
        assert rs.lock_state(path)[0] == "held"
    finally:
        holder.terminate()
        holder.wait()


# ---------------------------------------------------------------- wrapper paths


class FakeServer:
    """Stands in for ServerControl; records the lifecycle the wrapper drives."""

    def __init__(self, release_ok=True, start_error=None, stop_error=None):
        self.launch_issued = False
        self.stopped = 0
        self.release_ok = release_ok
        self.start_error = start_error
        self.stop_error = stop_error

    def start(self, startup_timeout=600):
        if self.start_error:
            raise SystemExit(self.start_error)
        self.launch_issued = True

    def stop_and_verify(self):
        self.stopped += 1
        if self.stop_error:
            raise self.stop_error
        return (self.release_ok,
                "GPU 1: 4 MiB, GPU 2: 4 MiB",
                "index, memory.used [MiB]\n0, 314 MiB\n1, 4 MiB\n2, 4 MiB\n5, 3936 MiB",
                "")


def _release(out_dir):
    return json.loads((out_dir / "gpu_release.json").read_text(encoding="utf-8"))


def _run(tmp_path, server, cmd=None):
    return rs.run_wrapped(cmd or [sys.executable, "-c", "pass"], tmp_path, True,
                          server=server, lock_path=tmp_path / "runner.lock")


def test_wrapper_completion_stops_server_and_verifies_release(tmp_path):
    server = FakeServer()
    rc = _run(tmp_path, server)

    assert rc == 0
    assert server.stopped == 1
    release = _release(tmp_path)
    assert release["reason"] == "completion"
    assert release["released"] is True
    assert rs.lock_state(tmp_path / "runner.lock")[0] == "free"


def test_wrapper_failure_still_stops_server_and_verifies_release(tmp_path):
    server = FakeServer()
    rc = _run(tmp_path, server, [sys.executable, "-c", "raise SystemExit(3)"])

    assert rc == 3
    assert server.stopped == 1
    assert _release(tmp_path)["reason"] == "failure"


def test_wrapper_unverified_release_forces_nonzero_exit(tmp_path):
    rc = _run(tmp_path, FakeServer(release_ok=False))

    assert rc == 1
    assert _release(tmp_path)["released"] is False


def test_wrapper_interrupt_stops_server_releases_and_exits_130(tmp_path, monkeypatch):
    def interrupted(proc):
        raise KeyboardInterrupt

    monkeypatch.setattr(rs, "wait_inner", interrupted)
    server = FakeServer()
    rc = _run(tmp_path, server)

    assert rc == 130
    assert server.stopped == 1
    release = _release(tmp_path)
    assert release["reason"] == "interrupt"
    assert release["released"] is True
    assert rs.lock_state(tmp_path / "runner.lock")[0] == "free"


def test_wrapper_normalizes_console_interrupt_child_code(tmp_path):
    # A child killed by the console event reports 0xC000013A, not a plain 130.
    rc = _run(tmp_path, FakeServer(),
              [sys.executable, "-c", "raise SystemExit(-1073741510)"])

    assert rc == 130
    assert _release(tmp_path)["reason"] == "interrupt"


def test_wrapper_release_failure_wins_over_interrupt(tmp_path, monkeypatch):
    def interrupted(proc):
        raise KeyboardInterrupt

    monkeypatch.setattr(rs, "wait_inner", interrupted)
    rc = _run(tmp_path, FakeServer(release_ok=False))

    assert rc == 1
    assert _release(tmp_path)["reason"] == "interrupt"


def test_wrapper_always_writes_the_proof_when_stop_raises(tmp_path):
    rc = _run(tmp_path, FakeServer(stop_error=subprocess.TimeoutExpired("ssh", 300)))

    assert rc == 1
    release = _release(tmp_path)
    assert release["released"] is False
    assert "stop failed" in release["detail"]


def test_wrapper_does_not_stop_a_server_it_did_not_start(tmp_path):
    # "Already running" is a fail-closed refusal, not an invitation to kill it.
    server = FakeServer(start_error="FATAL: the inference server is already there")
    with pytest.raises(SystemExit):
        _run(tmp_path, server)

    assert server.stopped == 0
    assert not (tmp_path / "gpu_release.json").exists()
    assert rs.lock_state(tmp_path / "runner.lock")[0] == "free"


def test_wrapper_second_instance_exits_without_touching_state(tmp_path):
    holder = _start_holder(tmp_path / "runner.lock")
    try:
        with pytest.raises(SystemExit) as exc:
            rs.run_wrapped([sys.executable, "-c", "pass"], tmp_path,
                           lock_path=tmp_path / "runner.lock")
        assert "another runner holds the lock" in str(exc.value)
        assert not (tmp_path / "gpu_release.json").exists()
    finally:
        holder.terminate()
        holder.wait()


# ------------------------------------------------------------- remote profiles


def test_default_profile_is_megabeast_unchanged():
    p = rs.resolve_profile()
    assert p.name == "megabeast"
    assert p.host == "192.168.55.23"
    assert p.user == "muja"
    assert p.gpu_ids == (1, 2)
    assert p.port == 9013
    assert p.auth == "key"
    assert p.stop_mode == "tmux"


def test_bigbeast_single_profile_targets_one_gpu_and_port_stop():
    p = rs.resolve_profile("bigbeast-single")
    assert p.host == "192.168.55.22"
    assert p.user == "miraz"
    assert p.gpu_ids == (0,)
    assert p.port == 9013
    assert p.auth == "password"
    assert p.stop_mode == "port"


def test_unknown_profile_fails_closed():
    with pytest.raises(SystemExit) as exc:
        rs.resolve_profile("no-such-host")
    assert "unknown server profile" in str(exc.value).lower()


def test_release_checks_the_profiled_gpu_and_port():
    csv = "index, memory.used [MiB]\n0, 4 MiB\n1, 22000 MiB\n"
    assert rs.gpus_released(csv, gpu_ids=(0,))[0] is True
    assert rs.release_verdict(csv, False, gpu_ids=(0,), port=9014)[0] is True
    ok, detail = rs.release_verdict(csv, True, gpu_ids=(0,), port=9014)
    assert ok is False
    assert "9014" in detail


def test_password_profile_stop_is_by_port_not_a_name_pattern():
    cmd = rs.remote_stop_command(gpu_ids=(0,), port=9013, stop_mode="port")
    assert "fuser -k 9013/tcp" in cmd
    assert "nvidia-smi --query-gpu=index,memory.used" in cmd
    assert "pkill" not in cmd
    assert "tmux" not in cmd


def test_bigbeast_launch_uses_the_muja_folder_and_one_gpu():
    launch = rs.resolve_profile("bigbeast-single").launch
    assert "/home/miraz/muja/models/qwen3vl-awq" in launch
    assert "/home/miraz/muja/logs/vllm.log" in launch
    assert "--tensor-parallel-size 1" in launch
    assert "--max-model-len {maxlen}" in launch
    assert "/dev/null" in launch


def test_password_profile_stop_reaps_orphaned_engine_by_exact_pid():
    cmd = rs.remote_stop_command(gpu_ids=(0,), port=9013, stop_mode="port")
    assert "fuser -k 9013/tcp" in cmd
    assert "pgrep" in cmd and "kill -TERM" in cmd
    assert "pkill" not in cmd


def test_bigbeast_launch_binds_the_profile_gpu():
    launch = rs.resolve_profile("bigbeast-single").launch
    assert "CUDA_VISIBLE_DEVICES={gpus}" in launch


def test_bigbeast_gpu1_profile_targets_the_second_gpu():
    p = rs.resolve_profile("bigbeast-single-gpu1")
    assert p.host == "192.168.55.22"
    assert p.user == "miraz"
    assert p.gpu_ids == (1,)
    assert p.gpus_env == "1"
    assert p.port == 9013
    assert p.auth == "password"
    assert p.stop_mode == "port"


def test_bigbeast_gpu1_launch_selects_gpu_one():
    launch = rs.resolve_profile("bigbeast-single-gpu1").launch.format(
        gpus="1", port=9013, maxlen=65536)
    assert "CUDA_VISIBLE_DEVICES=1" in launch


def test_password_profile_requires_an_explicit_ssh_helper():
    with pytest.raises(SystemExit) as exc:
        rs.ServerControl(profile="bigbeast-single")
    assert "ssh-helper" in str(exc.value).lower()

    sc = rs.ServerControl(profile="bigbeast-single",
                          ssh_helper="C:/tools/ssh_once.py")
    assert sc.ssh_cmd[1].endswith("ssh_once.py")
    assert sc.ssh_cmd[2] == "192.168.55.22"
    assert sc.ssh_cmd[3] == "miraz"


def test_cli_profile_reaches_server_control(tmp_path, monkeypatch):
    captured = {}

    class FakeServer:
        launch_issued = False

        def __init__(self, **kwargs):
            captured.update(kwargs)

        def start(self, startup_timeout=600):
            self.launch_issued = True

        def stop_and_verify(self):
            return True, "GPU 0: 4 MiB", "", ""

    monkeypatch.setattr(rs, "ServerControl", FakeServer)
    rc = rs.main(["run", "--manage-server", "--profile", "bigbeast-single",
                  "--out-dir", str(tmp_path),
                  "--lock-path", str(tmp_path / "runner.lock"),
                  "--", sys.executable, "-c", "pass"])
    assert rc == 0
    assert captured["profile"] == "bigbeast-single"
    assert captured["ssh_helper"] is None


def test_cli_maxlen_controls_the_server_context_window(tmp_path, monkeypatch):
    captured = {}

    class FakeServer:
        launch_issued = False

        def __init__(self, **kwargs):
            captured.update(kwargs)

        def start(self, startup_timeout=600):
            self.launch_issued = True

        def stop_and_verify(self):
            return True, "GPU 0: 4 MiB", "", ""

    monkeypatch.setattr(rs, "ServerControl", FakeServer)
    rc = rs.main(["run", "--manage-server", "--profile", "bigbeast-single",
                  "--maxlen", "65536", "--out-dir", str(tmp_path),
                  "--lock-path", str(tmp_path / "runner.lock"),
                  "--", sys.executable, "-c", "pass"])
    assert rc == 0
    assert captured["maxlen"] == 65536
    launch = rs.resolve_profile("bigbeast-single").launch.format(
        gpus="0", port=9013, maxlen=captured["maxlen"])
    assert "--max-model-len 65536" in launch


def test_cli_default_maxlen_is_8192(tmp_path, monkeypatch):
    captured = {}

    class FakeServer:
        launch_issued = False

        def __init__(self, **kwargs):
            captured.update(kwargs)

        def start(self, startup_timeout=600):
            self.launch_issued = True

        def stop_and_verify(self):
            return True, "GPU 0: 4 MiB", "", ""

    monkeypatch.setattr(rs, "ServerControl", FakeServer)
    rc = rs.main(["run", "--manage-server", "--profile", "bigbeast-single",
                  "--out-dir", str(tmp_path),
                  "--lock-path", str(tmp_path / "runner.lock"),
                  "--", sys.executable, "-c", "pass"])
    assert rc == 0
    assert captured["maxlen"] == 8192
