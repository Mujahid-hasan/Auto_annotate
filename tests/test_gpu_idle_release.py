"""Hermetic tests for the GPU idle-release watchdog.

Every OS seam is faked: nvidia-smi output, /proc cwd+cmdline, the clock, log
growth and the stop action. Nothing here touches a GPU, /proc or tmux.
"""

import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import gpu_idle_release as gir

OWNED = gir.ProcInfo("/home/muja/detector-ours", ("python", "server.py"))
MIRAZ = gir.ProcInfo("/home/miraz/ai-research", ("python", "train.py"))


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeProc:
    """Stand-in for /proc: pid -> ProcInfo."""

    def __init__(self, infos):
        self.infos = dict(infos)
        self.calls = []

    def __call__(self, pid):
        self.calls.append(pid)
        return self.infos.get(pid)


class SequenceProc:
    """Returns a scripted ProcInfo per call, then repeats the last one."""

    def __init__(self, sequence):
        self.sequence = list(sequence)
        self.last = sequence[-1]

    def __call__(self, pid):
        if self.sequence:
            self.last = self.sequence.pop(0)
        return self.last


class FakeRunner:
    """nvidia-smi / pid_command subprocess stand-in."""

    def __init__(self, compute="", gpus="", returncode=0, pid_command_output=None):
        self.compute = compute
        self.gpus = gpus
        self.returncode = returncode
        self.pid_command_output = pid_command_output
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        if args and args[0] == "nvidia-smi":
            if "--query-compute-apps" in args[1]:
                return SimpleNamespace(
                    returncode=self.returncode, stdout=self.compute,
                    stderr="driver error" if self.returncode else "")
            return SimpleNamespace(returncode=self.returncode,
                                   stdout=self.gpus, stderr="")
        if self.pid_command_output is not None:
            return SimpleNamespace(returncode=0, stdout=self.pid_command_output,
                                   stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class FakeStop:
    def __init__(self, returncode=0):
        self.returncode = returncode
        self.calls = []

    def __call__(self, command, cwd=None):
        self.calls.append((list(command), cwd))
        return SimpleNamespace(returncode=self.returncode, stdout="", stderr="")


def detector_service(tmp_path, **overrides):
    data = {
        "name": "detector-ours",
        "workdir": "/home/muja/detector-ours",
        "pid_file": str(tmp_path / "detector.pid"),
        "log": str(tmp_path / "detector.log"),
        "port": 8092,
        "gpus": [1],
        "stop": {"kind": "script", "command": ["/home/muja/detector-ours/stop.sh"]},
    }
    data.update(overrides)
    return gir.Service.from_dict(data)


def vllm_service(tmp_path, **overrides):
    data = {
        "name": "vllm-vlm",
        "workdir": "/home/muja/auto-annotate",
        "log": str(tmp_path / "vllm.log"),
        "port": 9013,
        "gpus": [1, 2],
        "stop": {"kind": "tmux", "session": "vllm-9013"},
    }
    data.update(overrides)
    return gir.Service.from_dict(data)


def make_watchdog(services, *, clock, proc, runner, stop, idle_minutes=15,
                  interval=60, dry_run=False):
    logger = gir.Logger(verbose=True)
    watchdog = gir.Watchdog(
        services, idle_minutes=idle_minutes, interval_s=interval,
        dry_run=dry_run, clock=clock, proc_reader=proc, runner=runner,
        stop_runner=stop, logger=logger,
    )
    return watchdog, logger


def run_ticks(watchdog, clock, count, interval=60):
    for _ in range(count):
        watchdog.tick()
        clock.advance(interval)


def append_log(path, text):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text)


def lines_with(logger, event):
    return [line for line in logger.lines if f"event={event}" in line]


# --------------------------------------------------------------------------
# Parsing and ownership
# --------------------------------------------------------------------------

def test_parse_compute_apps_accepts_two_and_three_columns():
    apps = gir.parse_compute_apps(
        "1234, 20000 MiB\n"
        "5678, GPU-aaaa, 100 MiB\n"
        "9012, N/A, 5 MiB\n"
        "No running processes found\n")
    assert [(a.pid, a.gpu_uuid, a.used_memory) for a in apps] == [
        (1234, "", "20000 MiB"),
        (5678, "GPU-aaaa", "100 MiB"),
        (9012, "", "5 MiB"),
    ]
    assert gir.parse_compute_apps("") == []


def test_parse_gpu_util_keeps_na_as_none():
    gpus = gir.parse_gpu_util("0, GPU-x, 91\n1, GPU-y, N/A\nbroken\n")
    assert gpus[0].util_pct == 91
    assert gpus[1].util_pct is None
    assert 1 in gpus and len(gpus) == 2


def test_ownership_is_the_allowlist_never_the_gpu():
    assert gir.is_owned(OWNED, ["/home/muja/"])

    assert not gir.is_owned(MIRAZ, ["/home/muja/"])
    # A shared prefix is not a parent directory.
    assert not gir.is_owned(gir.ProcInfo("/home/muja2/x"), ["/home/muja"])
    # cwd unreadable (another user) but the cmdline names a muja path: owned.
    assert gir.is_owned(gir.ProcInfo(None, ("python", "/home/muja/app.py")),
                        ["/home/muja"])
    assert not gir.is_owned(None, ["/home/muja"])


def test_service_match_uses_cwd_or_cmdline():
    service = gir.Service(name="detector-ours",
                          workdir="/home/muja/detector-ours",
                          stop={"kind": "script", "command": ["stop.sh"]})
    assert gir.service_matches(OWNED, service)
    assert not gir.service_matches(MIRAZ, service)
    via_cmdline = gir.ProcInfo("/tmp", ("python", "/home/muja/detector-ours/a.py"))
    assert gir.service_matches(via_cmdline, service)


def test_log_stamp_changes_with_growth(tmp_path):
    path = tmp_path / "service.log"
    assert gir.log_stamp(path) is None
    path.write_text("one")
    first = gir.log_stamp(path)
    path.write_text("one-two")
    second = gir.log_stamp(path)
    assert first != second
    assert gir.log_stamp(None) is None


# --------------------------------------------------------------------------
# Decisions
# --------------------------------------------------------------------------

def test_idle_service_is_stopped_after_the_threshold(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="0, GPU-xxxx, 90\n1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 15)
    assert stop.calls == []          # 14 min of idle: below the threshold
    run_ticks(watchdog, clock, 1)     # 15 min: stop
    assert stop.calls == [(["/home/muja/detector-ours/stop.sh"],
                           "/home/muja/detector-ours")]
    assert lines_with(logger, "stopped")
    run_ticks(watchdog, clock, 5)     # grace period: no second stop
    assert len(stop.calls) == 1


def test_zero_threshold_stops_in_one_tick(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, _ = make_watchdog([service], clock=clock, proc=proc,
                                runner=runner, stop=stop, idle_minutes=0)

    watchdog.tick()   # --once --idle-minutes 0 is a real one-shot check
    assert stop.calls == [(["/home/muja/detector-ours/stop.sh"],
                           "/home/muja/detector-ours")]


def test_busy_gpu_is_never_stopped(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 47\n")
    stop = FakeStop()
    watchdog, _ = make_watchdog([service], clock=clock, proc=proc,
                                runner=runner, stop=stop)

    run_ticks(watchdog, clock, 40)
    assert stop.calls == []


def test_log_growth_counts_as_activity(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    log = tmp_path / "detector.log"
    log.write_text("")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    for index in range(40):
        log.write_text("request " * (index + 1))
        watchdog.tick()
        clock.advance(60)
    assert stop.calls == []
    assert lines_with(logger, "activity")


def test_activity_resets_the_idle_timer(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    log = tmp_path / "detector.log"
    log.write_text("")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, _ = make_watchdog([service], clock=clock, proc=proc,
                                runner=runner, stop=stop)

    run_ticks(watchdog, clock, 10)    # 9 min idle
    log.write_text("a request arrived")
    watchdog.tick()                  # resets
    clock.advance(60)
    run_ticks(watchdog, clock, 14)    # only 14 min since the reset
    assert stop.calls == []


def test_health_polling_does_not_reset_the_idle_timer_with_a_log_pattern(tmp_path):
    clock = FakeClock()
    log = tmp_path / "vllm.log"
    log.write_text("")
    service = vllm_service(tmp_path, log_pattern="POST /")
    proc = FakeProc({2222: gir.ProcInfo("/home/muja/auto-annotate",
                                       ("python", "vllm", "serve"))})
    runner = FakeRunner(compute="2222, GPU-aaaa, 19000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n2, GPU-bbbb, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    for _ in range(16):
        append_log(log, 'INFO: 192.168.155.197:7229 - '
                        '"GET /health HTTP/1.1" 200 OK\n')
        watchdog.tick()
        clock.advance(60)
    # Health polling grows the log, but it is not real work: vLLM is stopped.
    assert stop.calls == [(["tmux", "kill-session", "-t", "vllm-9013"], None)]
    assert not lines_with(logger, "activity")


def test_matching_request_line_resets_the_idle_timer(tmp_path):
    clock = FakeClock()
    log = tmp_path / "vllm.log"
    log.write_text("")
    service = vllm_service(tmp_path, log_pattern="POST /")
    proc = FakeProc({2222: gir.ProcInfo("/home/muja/auto-annotate",
                                       ("python", "vllm", "serve"))})
    runner = FakeRunner(compute="2222, GPU-aaaa, 19000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n2, GPU-bbbb, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 10)    # 9 min idle
    append_log(log, 'INFO: 192.168.155.197:7229 - '
                    '"POST /v1/chat/completions HTTP/1.1" 200 OK\n')
    watchdog.tick()                  # an inference request arrived: reset
    clock.advance(60)
    assert lines_with(logger, "activity")
    run_ticks(watchdog, clock, 14)    # only 14 min since the reset
    assert stop.calls == []


def test_partial_log_line_is_matched_when_completed(tmp_path):
    clock = FakeClock()
    log = tmp_path / "detector.log"
    log.write_text("")
    service = detector_service(tmp_path, log_pattern="POST /detect")
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 10)
    append_log(log, 'INFO: "POST /det')   # no newline yet
    watchdog.tick()
    assert not lines_with(logger, "activity")
    append_log(log, 'ect HTTP/1.1" 200 OK\n')
    watchdog.tick()
    activity = lines_with(logger, "activity")
    assert activity and "log=True" in activity[0]


def test_without_a_log_pattern_any_growth_counts_as_activity(tmp_path):
    clock = FakeClock()
    log = tmp_path / "detector.log"
    log.write_text("")
    service = detector_service(tmp_path)   # no log_pattern: old behaviour
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    for _ in range(40):
        append_log(log, 'INFO: "GET /health HTTP/1.1" 200 OK\n')
        watchdog.tick()
        clock.advance(60)
    assert stop.calls == []
    assert lines_with(logger, "activity")


def test_miraz_process_on_an_idle_gpu_is_never_a_candidate(tmp_path):
    clock = FakeClock()
    # Even a pid file naming miraz's pid must not make it a candidate.
    (tmp_path / "detector.pid").write_text("4321\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({4321: MIRAZ})
    runner = FakeRunner(compute="4321, GPU-dddd, 30000 MiB\n",
                        gpus="4, GPU-dddd, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 40)
    assert stop.calls == []
    assert lines_with(logger, "pid_ignored")
    assert lines_with(logger, "service_down")
    assert not lines_with(logger, "idle_start")


def test_ownership_double_check_blocks_a_stop_when_cwd_changed(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    # One /proc read per idle tick (16 owned), then the pre-stop re-check
    # sees the process has moved into miraz's tree.
    proc = SequenceProc([OWNED] * 16 + [MIRAZ])
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 20)
    assert stop.calls == []
    blocked = lines_with(logger, "stop_blocked")
    assert blocked and "reason=not-owned" in blocked[0]


def test_dry_run_never_stops(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop, dry_run=True)

    run_ticks(watchdog, clock, 40)
    assert stop.calls == []
    assert lines_with(logger, "would_stop")
    assert not lines_with(logger, "stopping")


def test_tmux_service_is_stopped_with_kill_session(tmp_path):
    clock = FakeClock()
    (tmp_path / "vllm.log").write_text("idle")
    service = vllm_service(tmp_path)
    proc = FakeProc({2222: gir.ProcInfo("/home/muja/auto-annotate",
                                       ("python", "vllm", "serve"))})
    runner = FakeRunner(compute="2222, GPU-aaaa, 19000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n2, GPU-bbbb, 0\n")
    stop = FakeStop()
    watchdog, _ = make_watchdog([service], clock=clock, proc=proc,
                                runner=runner, stop=stop)

    run_ticks(watchdog, clock, 16)
    assert stop.calls == [(["tmux", "kill-session", "-t", "vllm-9013"], None)]


def test_pid_command_pids_are_still_ownership_checked(tmp_path):
    clock = FakeClock()
    (tmp_path / "vllm.log").write_text("idle")
    service = vllm_service(tmp_path, pid_command=["pgrep", "-f", "vllm serve"])
    proc = FakeProc({2222: MIRAZ, 3333: gir.ProcInfo(
        "/home/muja/auto-annotate", ("python", "vllm", "serve"))})
    runner = FakeRunner(compute="2222, GPU-aaaa, 19000 MiB\n"
                                "3333, GPU-bbbb, 19000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n2, GPU-bbbb, 0\n",
                        pid_command_output="2222\n3333\n")
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 16)
    # 2222 is miraz's and ignored; 3333 (cwd under the workdir) is the only
    # candidate and is stopped exactly once.
    assert stop.calls == [(["tmux", "kill-session", "-t", "vllm-9013"], None)]
    ignored = lines_with(logger, "pid_ignored")
    assert any("pid=2222" in line for line in ignored)


def test_a_failed_nvidia_smi_accrues_no_idle_time(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(returncode=1)
    stop = FakeStop()
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 40)
    assert stop.calls == []
    assert lines_with(logger, "gpu_query_failed")
    assert not lines_with(logger, "idle_start")


def test_stop_failure_is_logged_and_retried_after_the_grace(tmp_path):
    clock = FakeClock()
    (tmp_path / "detector.pid").write_text("1234\n")
    (tmp_path / "detector.log").write_text("idle")
    service = detector_service(tmp_path)
    proc = FakeProc({1234: OWNED})
    runner = FakeRunner(compute="1234, GPU-aaaa, 20000 MiB\n",
                        gpus="1, GPU-aaaa, 0\n")
    stop = FakeStop(returncode=1)
    watchdog, logger = make_watchdog([service], clock=clock, proc=proc,
                                     runner=runner, stop=stop)

    run_ticks(watchdog, clock, 16)
    assert len(stop.calls) == 1
    assert lines_with(logger, "stop_failed")


def test_structured_lines_carry_a_timestamp():
    logger = gir.Logger(verbose=True)
    logger("idle_start", service="detector-ours", pids=[1, 2])
    line = logger.lines[0]
    assert re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", line)
    assert "event=idle_start" in line
    assert "service=detector-ours" in line
    assert "pids=1,2" in line


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def test_load_config_applies_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"services": [{"name": "s", "workdir": "/home/muja/s",'
        ' "stop": {"kind": "script", "command": ["/home/muja/s/stop.sh"]}}]}')
    config = gir.load_config(path)
    assert config["allow_roots"] == gir.DEFAULT_ALLOW_ROOTS
    assert config["idle_minutes"] == gir.DEFAULT_IDLE_MINUTES
    assert config["interval_s"] == gir.DEFAULT_INTERVAL_S
    assert config["services"][0].name == "s"


def test_load_config_rejects_unknown_stop_kind(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"services": [{"name": "s", "workdir": "/home/muja/s",'
        ' "stop": {"kind": "magic"}}]}')
    try:
        gir.load_config(path)
    except ValueError as exc:
        assert "stop kind" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_load_config_rejects_an_invalid_log_pattern(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"services": [{"name": "s", "workdir": "/home/muja/s",'
        ' "log_pattern": "POST (",'
        ' "stop": {"kind": "script", "command": ["/home/muja/s/stop.sh"]}}]}')
    try:
        gir.load_config(path)
    except ValueError as exc:
        assert "log_pattern" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_megabeast_config_counts_only_request_lines():
    repo = Path(__file__).resolve().parent.parent
    config = gir.load_config(repo / "scripts" / "gpu_idle_release.megabeast.json")
    patterns = {service.name: service.log_pattern for service in config["services"]}
    assert patterns == {"detector-ours": "POST /detect", "vllm-vlm": "POST /"}


def test_example_config_parses():
    repo = Path(__file__).resolve().parent.parent
    config = gir.load_config(repo / "scripts" / "gpu_idle_release.example.json")
    names = [service.name for service in config["services"]]
    assert names == ["detector-ours", "sam3-ours", "vllm-vlm"]
    assert config["services"][0].stop["kind"] == "script"
    assert config["services"][2].stop == {"kind": "tmux", "session": "vllm-9013"}


def test_deploy_script_plans_exactly_one_connection():
    repo = Path(__file__).resolve().parent.parent
    script = repo / "scripts" / "deploy_gpu_idle_release.ps1"
    deploy = subprocess.run(
        ["powershell", "-NoProfile", "-File", str(script), "-DryRun"],
        capture_output=True, text=True)
    assert deploy.returncode == 0, deploy.stderr
    assert deploy.stdout.count("ssh ") == 1
    status = subprocess.run(
        ["powershell", "-NoProfile", "-File", str(script), "-Status", "-DryRun"],
        capture_output=True, text=True)
    assert status.returncode == 0, status.stderr
    assert status.stdout.count("ssh ") == 1
