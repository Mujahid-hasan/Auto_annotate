"""service_lifecycle: managed start/stop around a pipeline, all seams faked.

The SSH connection is the rate-limited resource on the GPU box, so the tests
assert on the exact scripts sent (one start, one stop, order, rollback) and
never touch a real host. HTTP is a fake handler over the same URL constants
the module uses; the clock is fake so the readiness and release waits finish
instantly.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

import service_lifecycle as sl


IDLE = {0: 340, 1: 4, 2: 5, 3: 4, 4: 3930, 5: 280}


class FakeClock:
    """Monotonic time that only moves when something sleeps."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeBox:
    """A tiny model of the GPU box behind the HTTP and SSH seams.

    Starting a service marks it up and allocates GPU memory; stopping it frees
    the memory unless ``free_on_stop`` is false (the failed-release case).
    ``never_ready`` keeps a service's readiness probe down even after start.
    """

    GPUS = {"sam3": (1, 2, 3), "detector": (1,), "vlm": (2, 3)}

    def __init__(self, up=(), used=None, never_ready=(), free_on_stop=True,
                 start_rc=0, stop_rc=0):
        self.up = set(up)
        self.used = dict(IDLE if used is None else used)
        self.never_ready = set(never_ready)
        self.free_on_stop = free_on_stop
        self.start_rc = start_rc
        self.stop_rc = stop_rc
        self.scripts = []
        self.posts = []
        self.frames = [{"i": 0, "name": "a.jpg"}, {"i": 1, "name": "b.jpg"}]

    # HTTP ------------------------------------------------------------------
    def get(self, url, headers=None, timeout=5.0):
        if url == sl.GPU_AGENT_URL:
            return 200, json.dumps({
                "ts": "2026-12-12T06:00:00Z", "hostname": "megabeast",
                "gpus": [{"index": index, "name": "RTX 4000 Ada",
                          "used_mib": used, "total_mib": 20475}
                         for index, used in sorted(self.used.items())]})
        for service in sl.SERVICES:
            if url == service["base"] + service["probe"]:
                if service["name"] in self.up and \
                        service["name"] not in self.never_ready:
                    return 200, "{}"
                raise OSError("connection refused")
        if url.endswith("/api/frames"):
            return 200, json.dumps({"current": 0,
                                    "n_images": len(self.frames),
                                    "rows": self.frames})
        raise AssertionError(f"unexpected GET {url}")

    def post(self, url, headers=None, data=None, timeout=30.0):
        self.posts.append({"url": url, "headers": dict(headers or {}),
                           "body": data})
        if url == "http://192.168.55.23:8091/api/open":
            return 200, "{}"
        raise AssertionError(f"unexpected POST {url}")

    # SSH -------------------------------------------------------------------
    def ssh(self, script):
        self.scripts.append(script)
        for service in sl.SERVICES:
            if service["start_cmd"] in script:
                self.up.add(service["name"])
                for index in self.GPUS[service["name"]]:
                    self.used[index] = 15000
            if service["stop_cmd"] in script:
                self.up.discard(service["name"])
                if self.free_on_stop:
                    for index in self.GPUS[service["name"]]:
                        self.used[index] = 4
        if "START_ISSUED" in script:
            return subprocess.CompletedProcess(["ssh"], self.start_rc,
                                               "start out", "start err")
        return subprocess.CompletedProcess(["ssh"], self.stop_rc,
                                           "stop out", "stop err")


class FakeResult:
    def __init__(self, status="ok", exit_code=0, error=None):
        self.status = status
        self.exit_code = exit_code
        self.error = error


def small_config():
    return sl.LifecycleConfig(
        service_timeouts={"sam3": 20.0, "detector": 20.0, "vlm": 20.0},
        readiness_interval_s=5.0,
        release_timeout_s=20.0,
        release_interval_s=5.0)


def run(box, out_dir, pipeline=None, config=None, image_name=None):
    clock = FakeClock()
    calls = {"pipeline": 0}

    def default_pipeline():
        calls["pipeline"] += 1
        return FakeResult()

    result = sl.run_managed(
        pipeline or default_pipeline, out_dir=Path(out_dir) / "run",
        config=config or small_config(), http_get=box.get,
        http_post=box.post, ssh=box.ssh, clock=clock, sleep=clock.sleep,
        log=lambda message: None, image_name=image_name)
    return result, calls


def entries(result):
    return {entry["name"]: entry for entry in result.record["services"]}


# --- The GPU guard ----------------------------------------------------------

def test_a_few_hundred_mib_is_idle_but_thousands_is_busy():
    box = FakeBox(used={0: 340, 1: 300, 2: 400, 3: 350, 4: 3930, 5: 280})
    state = sl.read_gpu_state(sl.LifecycleConfig(), box.get)
    assert state["free"] is True
    box.used[3] = 2000
    state = sl.read_gpu_state(sl.LifecycleConfig(), box.get)
    assert state["free"] is False and state["busy"] == [3]
    with pytest.raises(sl.GpuBusy):
        sl.gpu_guard(state)


def test_gpu_busy_refuses_before_any_ssh(tmp_path):
    box = FakeBox(used={**IDLE, 2: 15200})
    result, calls = run(box, tmp_path)
    assert result.exit_code == 3
    assert result.record["error"]["kind"] == "gpu_busy"
    assert "GPU 2" in result.record["error"]["message"]
    assert "15,200 MiB" in result.record["error"]["message"]
    assert box.scripts == [] and calls["pipeline"] == 0
    written = json.loads(result.lifecycle_path.read_text())
    assert written["error"]["kind"] == "gpu_busy"


def test_a_gpu_missing_from_the_agent_refuses(tmp_path):
    box = FakeBox(used={0: 340, 1: 4, 2: 5})       # GPU 3 is not reported
    result, _ = run(box, tmp_path)
    assert result.exit_code == 3
    assert "GPU 3" in result.record["error"]["message"]


def test_an_unreadable_gpu_agent_refuses(tmp_path):
    def get(url, headers=None, timeout=5.0):
        raise OSError("no route to host")

    result = sl.run_managed(
        lambda: FakeResult(), out_dir=tmp_path / "run", config=small_config(),
        http_get=get, ssh=lambda script: None,
        clock=FakeClock(), sleep=lambda seconds: None,
        log=lambda message: None)
    assert result.exit_code == 3
    assert result.record["error"]["kind"] == "gpu_unreadable"
    assert "no route" in result.record["error"]["message"]


# --- Start / stop shape -----------------------------------------------------

def test_start_is_one_ssh_in_order_then_stop_is_one_ssh_reversed(tmp_path):
    box = FakeBox()
    result, calls = run(box, tmp_path)
    assert result.exit_code == 0 and calls["pipeline"] == 1
    assert len(box.scripts) == 2
    start, stop = box.scripts
    start_at = [start.index(service["start_cmd"]) for service in sl.SERVICES]
    assert start_at == sorted(start_at), "SAM3, detector, VLM - in that order"
    stop_at = [stop.index(service["stop_cmd"])
               for service in reversed(sl.SERVICES)]
    assert stop_at == sorted(stop_at), "VLM, detector, SAM3 - reverse order"
    assert result.record["ssh_connections"] == 2
    for entry in entries(result).values():
        assert entry["start"] == "started" and entry["stop"] == "stopped"
    assert result.record["release"]["verified"] is True


def test_services_already_up_are_reused_and_never_stopped(tmp_path):
    box = FakeBox(up={"sam3", "detector", "vlm"},
                  used={**IDLE, 1: 15000, 2: 15000, 3: 15000})
    result, calls = run(box, tmp_path)
    assert calls["pipeline"] == 1
    assert box.scripts == [], "nothing to start, nothing to stop"
    assert result.record["ssh_connections"] == 0
    assert result.record["release"]["verified"] is None
    for entry in entries(result).values():
        assert entry["start"] == "reused" and entry["stop"] == "skipped"
    assert result.record["gpu"]["before"]["free"] is False


def test_only_the_services_started_are_stopped(tmp_path):
    box = FakeBox(up={"detector"})
    result, _ = run(box, tmp_path)
    start, stop = box.scripts
    assert sl.SERVICES[0]["start_cmd"] in start       # SAM3 started
    assert sl.SERVICES[1]["start_cmd"] not in start   # detector reused
    assert sl.SERVICES[2]["start_cmd"] in start       # VLM started
    assert sl.SERVICES[1]["stop_cmd"] not in stop
    assert sl.SERVICES[0]["stop_cmd"] in stop
    assert sl.SERVICES[2]["stop_cmd"] in stop
    assert entries(result)["detector"] == {
        "name": "detector", "label": "Detector", "start": "reused",
        "ready_s": None, "stop": "skipped", "stop_s": None}


# --- Failure paths ----------------------------------------------------------

def test_readiness_timeout_rolls_back_what_was_started(tmp_path):
    box = FakeBox(never_ready={"vlm"})
    result, calls = run(box, tmp_path)
    assert result.exit_code == 4
    assert result.record["error"]["kind"] == "start_timeout"
    assert "VLM" in result.record["error"]["message"]
    assert result.record["rollback"] is True
    assert len(box.scripts) == 2, "the start then the rollback stop"
    assert calls["pipeline"] == 0
    vlm = entries(result)["vlm"]
    assert vlm["start"] == "started" and vlm["stop"] == "stopped"


def test_start_ssh_failure_is_reported_and_rolled_back(tmp_path):
    box = FakeBox(start_rc=1)
    result, calls = run(box, tmp_path)
    assert result.exit_code == 4
    assert result.record["error"]["kind"] == "start_failed"
    assert result.record["rollback"] is True
    assert len(box.scripts) == 2 and calls["pipeline"] == 0


def test_pipeline_failure_still_stops_in_the_finally(tmp_path):
    box = FakeBox()
    result, _ = run(box, tmp_path,
                    pipeline=lambda: FakeResult("failed", 1,
                                                {"message": "boom"}))
    assert result.exit_code == 1
    assert len(box.scripts) == 2
    assert result.record["pipeline"]["status"] == "failed"
    assert result.record["release"]["verified"] is True


def test_pipeline_exception_is_recorded_and_still_stops(tmp_path):
    box = FakeBox()

    def explode():
        raise RuntimeError("kaboom")

    result, _ = run(box, tmp_path, pipeline=explode)
    assert result.exit_code == 2
    assert "kaboom" in result.record["pipeline"]["error"]
    assert len(box.scripts) == 2
    assert result.record["release"]["verified"] is True


def test_a_release_that_does_not_happen_is_recorded_and_exits_5(tmp_path):
    box = FakeBox(free_on_stop=False)
    result, _ = run(box, tmp_path)
    assert result.record["release"]["verified"] is False
    assert result.record["gpu"]["after"]["free"] is False
    assert result.exit_code == 5


# --- SAM3 generation -------------------------------------------------------

def test_sam3_generation_is_opened_for_the_annotator_and_frames_confirmed(
        tmp_path):
    box = FakeBox(up={"sam3", "detector", "vlm"})
    result, _ = run(box, tmp_path, image_name="a.jpg")
    assert len(box.posts) == 1
    post = box.posts[0]
    assert post["url"] == "http://192.168.55.23:8091/api/open"
    assert post["headers"]["X-Annotator"] == "autoannot-experiment"
    assert json.loads(post["body"]) == {"focus": "bobcat",
                                       "version": "ours_v1"}
    generation = result.record["sam3_generation"]
    assert generation["n_images"] == 2
    assert generation["holds_image"] is True
    assert generation["names"] == ["a.jpg", "b.jpg"]


def test_a_frame_the_generation_does_not_hold_is_recorded_as_such(tmp_path):
    box = FakeBox(up={"sam3", "detector", "vlm"})
    result, _ = run(box, tmp_path, image_name="elsewhere.jpg")
    assert result.record["sam3_generation"]["holds_image"] is False


# --- The recorded schema ---------------------------------------------------

def test_lifecycle_json_matches_the_documented_schema(tmp_path):
    box = FakeBox()
    result = run(box, tmp_path)[0]
    payload = json.loads(result.lifecycle_path.read_text())
    sl.validate_lifecycle(payload)
    assert payload["schema"] == 1 and payload["managed"] is True
    assert payload["gpu"]["before"]["free"] is True
    assert payload["gpu"]["after"]["free"] is True
    assert payload["pipeline"] == {"status": "ok", "exit_code": 0,
                                   "error": None}
    assert payload["release"]["verified"] is True
    assert set(payload["timings"]) >= {"guard_s", "start_s", "pipeline_s",
                                       "stop_s", "release_s", "total_s"}

    missing = dict(payload)
    missing.pop("release")
    with pytest.raises(ValueError, match="release"):
        sl.validate_lifecycle(missing)
    bad_action = json.loads(json.dumps(payload))
    bad_action["services"][0]["start"] = "maybe"
    with pytest.raises(ValueError, match="start"):
        sl.validate_lifecycle(bad_action)
    bad_release = json.loads(json.dumps(payload))
    bad_release["release"]["verified"] = "yes"
    with pytest.raises(ValueError, match="verified"):
        sl.validate_lifecycle(bad_release)


# --- The real SSH invocation shape -----------------------------------------

def test_ssh_bash_is_one_connection_with_bash_s_and_cr_stripped(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, b"ok", b"")

    monkeypatch.setattr(sl.subprocess, "run", fake_run)
    proc = sl.ssh_bash("echo one\r\necho two\r\n", sl.LifecycleConfig())
    argv, kwargs = calls[0]
    assert argv == ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
                    "muja@192.168.55.23", "bash -s"]
    assert kwargs["input"] == b"echo one\necho two\n"
    assert proc.returncode == 0 and proc.stdout == "ok"


def test_the_managed_cli_wraps_run_single_arguments():
    import run_single_managed

    args = run_single_managed._parse_args(
        ["--image", "picture.jpg", "--out", "reports/single/try"])
    assert args.image == "picture.jpg"
    assert args.out == "reports/single/try"
    assert args.arm.endswith("a4_find_all.json")


def test_the_real_post_seam_sends_json_bytes(monkeypatch):
    seen = {}

    class Response:
        status = 200

        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=10.0):
        seen.update(data=request.data,
                    content=request.get_header("Content-type"),
                    timeout=timeout)
        return Response()

    monkeypatch.setattr(sl.urllib.request, "urlopen", fake_urlopen)
    status, _body = sl.http_post_json(
        "http://192.168.55.23:8091/api/open", {"X-Annotator": "a"},
        b'{"focus":"bobcat"}', timeout=3.0)
    assert status == 200
    assert seen["data"] == b'{"focus":"bobcat"}'
    assert seen["content"] == "application/json"
    assert seen["timeout"] == 3.0


def test_the_real_http_seam_reads_the_agent_as_a_get_with_its_timeout(
        monkeypatch):
    """The default seam must send the timeout as a timeout, not as a body."""
    seen = {}

    class Response:
        status = 200

        def read(self):
            return (b'{"ts": "T", "gpus": [{"index": 1, "used_mib": 4}, '
                    b'{"index": 2, "used_mib": 5}, '
                    b'{"index": 3, "used_mib": 4}]}')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=10.0):
        seen.update(url=request.full_url, data=request.data, timeout=timeout)
        return Response()

    monkeypatch.setattr(sl.urllib.request, "urlopen", fake_urlopen)
    config = sl.LifecycleConfig()
    state = sl.read_gpu_state(config)
    assert seen["url"] == sl.GPU_AGENT_URL
    assert seen["data"] is None
    assert seen["timeout"] == config.http_timeout_s
    assert state["free"] is True
