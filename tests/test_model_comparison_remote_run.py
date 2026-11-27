"""Ticket #18: bounded remote launch and teardown.

External behaviour only: the CLI is exercised as a subprocess with fake ssh/scp
binaries injected on the command line. The tests assert on files, JSON and exit
status. No real remote host, no GPU and no private imports.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "model_comparison" / "remote_run.py"
SCRATCH = "/home/miraz/muja/comparison"


def write_json(path, payload):
    Path(path).write_text(
        json.dumps(payload, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def decision_bundle(tmp_path, **overrides):
    """A locally supplied decision plus the gate artifacts it must match."""
    folder = tmp_path / "decision"
    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1, "class": "excavator", "profile": "miraz-gpu0",
        "gpu_ids": [0], "scratch_root": SCRATCH, "writes": [SCRATCH],
        "authorised": True, "launched": False, "execution_mode": "not executed",
        "announcement_id": "a" * 64,
        "announced_at": "2026-11-26T13:40:33Z",
        "approved_at": "2026-11-26T13:44:10Z", "approved_by": "owner",
        "go_ahead_provenance": "test fixture; not an owner approval",
        "remote_contacts": [], "remote_commands": [],
        "read_only": ["/home/miraz/muja"],
    }
    payload.update(overrides)
    path = folder / "launch_decision.json"
    write_json(path, payload)
    shared = {key: payload[key] for key in
              ("announcement_id", "class", "profile", "gpu_ids", "scratch_root")}
    write_json(folder / "go_ahead_request.json", {
        **shared, "schema_version": 1,
        "announced_at": payload["announced_at"], "read_only": []})
    write_json(folder / "owner_go_ahead.json", {
        **shared, "schema_version": 1,
        "approved_by": "owner", "approved_at": payload["approved_at"]})
    return path


def fake_remote(tmp_path, name):
    """An executable ssh/scp stand-in that logs argv and simulates fetches."""
    script = tmp_path / f"fake_{name}.py"
    script.write_text(
        "import json, os, pathlib, sys\n"
        "log = pathlib.Path(os.environ['FAKE_REMOTE_LOG'])\n"
        "with log.open('a', encoding='utf-8') as handle:\n"
        f"    handle.write(json.dumps({{'tool': {name!r}, 'argv': sys.argv[1:]}}) + '\\n')\n"
        "joined = ' '.join(sys.argv[1:])\n"
        "marker = os.environ.get('FAKE_REMOTE_FAIL_ON', '')\n"
        "if marker and marker in joined:\n"
        "    print('simulated remote failure', file=sys.stderr)\n"
        "    raise SystemExit(1)\n"
        "if any(token.endswith(('.json', '.jsonl')) for token in sys.argv[1:]):\n"
        "    destination = pathlib.Path(sys.argv[-1])\n"
        "    remote = '@' in str(destination) and ':' in str(destination)\n"
        "    if not remote and destination.suffix in ('.json', '.jsonl'):\n"
        "        destination.parent.mkdir(parents=True, exist_ok=True)\n"
        "        destination.write_text(json.dumps({'fake': True, 'status': 'complete'}) + '\\n',\n"
        "                               encoding='utf-8')\n",
        encoding="utf-8")
    if sys.platform == "win32":
        wrapper = tmp_path / f"fake_{name}.cmd"
        wrapper.write_text(
            f"@echo off\r\n\"{sys.executable}\" \"{script}\" %*\r\nexit /b %errorlevel%\r\n",
            encoding="utf-8")
    else:
        wrapper = tmp_path / f"fake_{name}"
        wrapper.write_text(
            f"#!/bin/sh\nexec \"{sys.executable}\" \"{script}\" \"$@\"\n", encoding="utf-8")
        wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    return wrapper


def run_cli(tmp_path, decision, *extra, ssh=None, scp=None, log=None, fail_on=None,
            class_name="excavator"):
    log = log or tmp_path / "remote_log.jsonl"
    env = {**os.environ, "FAKE_REMOTE_LOG": str(log)}
    if fail_on:
        env["FAKE_REMOTE_FAIL_ON"] = fail_on
    out = tmp_path / "reports"
    command = [
        sys.executable, str(CLI),
        "--class", class_name,
        "--decision", str(decision),
        "--dataset-root", str(tmp_path / "dataset"),
        "--frozen-dir", str(tmp_path / "frozen"),
        "--out-dir", str(out),
        "--ssh-bin", str(ssh or fake_remote(tmp_path, "ssh")),
        "--scp-bin", str(scp or fake_remote(tmp_path, "scp")),
        *extra,
    ]
    proc = subprocess.run(command, capture_output=True, text=True, cwd=REPO, env=env)
    return proc, out, log


def remote_log(path):
    if not Path(path).exists():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def test_dry_run_makes_no_remote_calls(tmp_path):
    """A dry announcement never contacts the host or mutates the decision."""
    decision = decision_bundle(tmp_path)
    before = read_json(decision)
    proc, out, log = run_cli(tmp_path, decision, "--dry-run")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert remote_log(log) == []
    plan = read_json(out / "remote_plan.json")
    assert plan["launched"] is False
    assert plan["host"] == "miraz@192.168.55.22"
    assert read_json(decision) == before


def test_refuses_a_scratch_outside_the_dedicated_folder(tmp_path):
    """Even an authorised decision cannot widen the write boundary."""
    for scratch in ("/home/miraz/muja", SCRATCH + "/../escape", "/tmp/anything"):
        decision = decision_bundle(tmp_path, scratch_root=scratch)
        proc, out, log = run_cli(tmp_path, decision)
        assert proc.returncode != 0, scratch + proc.stdout + proc.stderr
        assert "scratch" in proc.stderr.lower(), proc.stderr
        assert remote_log(log) == []
        assert not (out / "excavator" / "results.json").exists()


def test_refuses_shell_metacharacters_in_the_class_name(tmp_path):
    """A class name becomes part of a remote shell command: allow-list it."""
    injected = "excavator;rm -rf /home/miraz/muja"
    decision = decision_bundle(tmp_path, **{"class": injected})
    proc, out, log = run_cli(tmp_path, decision, class_name=injected)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "class" in proc.stderr.lower(), proc.stderr
    assert remote_log(log) == []
    assert read_json(decision)["launched"] is False


def test_happy_path_launches_fetches_and_tears_down(tmp_path):
    """Real launch boundary: one host, one scratch folder, then cleanup."""
    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(tmp_path, decision)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (out / "excavator" / "results.json").is_file()
    assert (out / "excavator" / "progress.json").is_file()
    updated = read_json(decision)
    assert updated["launched"] is True
    assert updated["execution_mode"] == "launched"
    assert updated["remote_contacts"] == ["miraz@192.168.55.22"]
    assert updated["remote_commands"]
    calls = remote_log(log)
    assert calls and all(call["tool"] in ("ssh", "scp") for call in calls)
    assert calls[-1]["tool"] == "ssh"
    teardown = " ".join(calls[-1]["argv"])
    assert "rm -rf" in teardown and SCRATCH in teardown
    for call in calls:
        for token in call["argv"]:
            if token.startswith("/home/miraz/muja"):
                assert token == SCRATCH or token.startswith(
                    SCRATCH + "/"), (call, token)


def test_remote_failure_does_not_mark_launched(tmp_path):
    """A failed remote command refuses to claim a launch or publish results."""
    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(tmp_path, decision, fail_on="run_benchmark.py")
    assert proc.returncode != 0, proc.stdout
    assert read_json(decision)["launched"] is False
    assert not (out / "excavator" / "results.json").exists()
    assert remote_log(log)


def test_keep_scratch_on_failure_preserves_scratch(tmp_path):
    """A failed attempt keeps staged scratch so a reuse retry can skip staging."""
    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(
        tmp_path, decision, "--keep-scratch-on-failure",
        fail_on="run_benchmark.py")
    assert proc.returncode != 0, proc.stdout
    assert read_json(decision)["launched"] is False
    calls = remote_log(log)
    assert calls
    teardowns = [" ".join(c["argv"]) for c in calls if "rm -rf" in " ".join(c["argv"])]
    assert teardowns == [], teardowns


def test_keep_scratch_on_failure_still_tears_down_on_success(tmp_path):
    """The preserve flag applies only to failures; success always releases scratch."""
    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(tmp_path, decision, "--keep-scratch-on-failure")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    calls = remote_log(log)
    assert any("rm -rf" in " ".join(c["argv"]) for c in calls)


def test_timm_fixed_input_backbone_is_rebuilt_at_harness_resolution(monkeypatch):
    """Full-registry backbones with a fixed non-224 input must accept 224 crops."""
    import importlib.util
    import sys
    from types import SimpleNamespace

    scripts = CLI.parent
    sys.path.insert(0, str(scripts))
    try:
        spec = importlib.util.spec_from_file_location(
            "_adapters_under_test", scripts / "adapters.py")
        adapters = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adapters)
    finally:
        sys.path.remove(str(scripts))

    calls = []

    class FakeModel:
        default_cfg = {"input_size": (3, 256, 256), "fixed_input_size": True}

    def fake_create_model(name, pretrained=False, **kwargs):
        calls.append((name, pretrained, kwargs))
        return FakeModel()

    monkeypatch.setitem(
        sys.modules, "timm", SimpleNamespace(create_model=fake_create_model))
    backbone = adapters.Backbone(
        "swinv2_tiny", "timm", "timm.create_model:swinv2_tiny_window16_256",
        "timm IN-22k", ("LP",), "fake")
    assert isinstance(adapters.build_encoder(backbone), FakeModel)
    assert calls == [
        ("swinv2_tiny_window16_256", False, {}),
        ("swinv2_tiny_window16_256", False, {"img_size": 224}),
    ]


def test_watchdog_token_matches_the_host_safety_check(tmp_path):
    """The armed token must satisfy the remote watchdog's 32-hex validation."""
    import re

    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(tmp_path, decision, "--reuse-scratch", "--dry-run")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    commands = read_json(out / "remote_plan.json")["remote_commands"]
    armed = [command for command in commands
             if "nohup" in command and "watchdog.py" in command]
    assert len(armed) == 1, armed
    match = re.search(r"--token ([0-9a-f]+)", armed[0])
    assert match and len(match.group(1)) == 32, armed[0]
    touched = [command for command in commands if " touch " in command]
    assert len(touched) == 1 and match.group(1) in touched[0], touched


def test_scp_steps_use_a_bounded_transfer_timeout():
    """A stalled SFTP session must fail and retry instead of hanging the launch."""
    import importlib.util
    import sys
    from types import SimpleNamespace

    sys.path.insert(0, str(CLI.parent))
    try:
        spec = importlib.util.spec_from_file_location("_remote_run_under_test", CLI)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(CLI.parent))
    args = SimpleNamespace(timeout="86400")
    assert module.step_timeout(args, {"tool": "scp"}) == 300
    assert module.step_timeout(args, {"tool": "ssh"}) == 86400
    assert module.step_timeout(SimpleNamespace(timeout="120"), {"tool": "scp"}) == 120


def test_reuse_scratch_watchdog_kill_does_not_match_its_own_command(tmp_path):
    """The stale-watchdog pkill must not match the shell that runs it."""
    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(tmp_path, decision, "--reuse-scratch", "--dry-run")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    plan = read_json(out / "remote_plan.json")
    kills = [command for command in plan["remote_commands"] if "pkill" in command]
    assert len(kills) == 1, kills
    command = kills[0]
    # A bare 'watchdog.py' pattern also matches this command's own shell and
    # kills the ssh session; the bracket escape matches the real process only.
    assert "[w]atchdog.py" in command, command
    assert "pkill -f /home/miraz/muja/comparison/watchdog.py" not in command, command
    # Quoting also stops the remote shell from glob-expanding the bracket
    # escape back to 'watchdog.py' when a staged watchdog file exists.
    assert "'/home/miraz/muja/comparison/[w]atchdog.py'" in command, command
