#!/usr/bin/env python3
"""Ticket #18 — bounded remote launch, result fetch and teardown.

This CLI is the ONLY path that contacts the GPU host. It refuses to act until a
matching launch decision has been produced by ``safe_execution.py check`` (run
without ``--dry-run``), and it is bounded to ONE dedicated scratch folder:

    host   miraz@192.168.55.22   (constant, never derived from input)
    writes /home/miraz/muja/comparison  and nothing outside it

Teardown deletes that folder's CONTENTS, never the parent ``~/muja``. Every
remote command is logged into the decision artifact after a successful run.
``--dry-run`` performs zero remote calls and writes a plan JSON instead.
"""
from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import posixpath
import re
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path

from run_benchmark import atomic_write_json, validate_launch_decision

HOST = "miraz@192.168.55.22"
SCRATCH_ROOT = "/home/miraz/muja/comparison"
REPO = Path(__file__).resolve().parents[2]


class RemoteError(Exception):
    """An out-of-bound or failed remote operation; no launch is claimed."""


# The class name is interpolated into a remote shell command: OpenSSH joins the
# post-host argv into one string for the remote shell, so metacharacters would
# execute on the host. Allow-list plain identifiers only.
SAFE_CLASS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

# The interpreter is part of a remote shell command too. Only reviewed host
# interpreters may be named; a venv must be used to reach CUDA-capable torch.
ALLOWED_PYTHON = (
    "python",
    "/home/miraz/vllm-env/bin/python",
    "/home/miraz/vllm/venv/bin/python",
)
# A path becomes part of an OpenSSH command; the remote shell would execute
# metacharacters just as it would in the class name. Allow plain paths only.
SAFE_PATH_ARG = re.compile(r"^/[A-Za-z0-9_./+-]*$")


def validate_class(name: str) -> str:
    if not SAFE_CLASS.fullmatch(name):
        raise RemoteError(
            f"class name {name!r} contains unsupported characters; only letters, "
            "digits, '-' and '_' are allowed in a remote command; refused")
    return name


def validate_pythonpath(value: str) -> str:
    """Containment plus a shell-safe character allow-list."""
    normalised = remote_path(value)
    if not SAFE_PATH_ARG.fullmatch(normalised):
        raise RemoteError(
            f"pythonpath {value!r} contains unsupported characters; a remote "
            "shell command would interpret them; refused")
    return normalised


def validate_python(value: str, *, install: bool = False) -> str:
    if value not in ALLOWED_PYTHON:
        raise RemoteError(
            f"python {value!r} is not a reviewed host interpreter; refused")
    if install and value == "python":
        raise RemoteError(
            "installing packages requires a venv interpreter, not the system python; refused")
    return value


def remote_path(path: str) -> str:
    """Normalise and assert containment in the ONE dedicated scratch folder."""
    normalised = posixpath.normpath(path)
    if normalised != SCRATCH_ROOT and not normalised.startswith(SCRATCH_ROOT + "/"):
        raise RemoteError(
            f"remote path {path!r} is outside the dedicated folder {SCRATCH_ROOT}; refused")
    return normalised


def build_plan(args, decision: dict, scratch: str) -> list[dict]:
    """Construct every remote call before running any of them."""
    cls = args.class_name
    scripts = Path(args.scripts_dir).resolve() if args.scripts_dir else (
        REPO / "scripts" / "model_comparison")
    dataset = Path(args.dataset_root).resolve()
    frozen = Path(args.frozen_dir).resolve()
    local_class = Path(args.out_dir).resolve() / cls
    decision_dir = Path(args.decision).resolve().parent
    gpu = int(decision["gpu_ids"][0])
    python = validate_python(args.python, install=args.install_timm)
    pythonpath = validate_pythonpath(args.pythonpath) if args.pythonpath else None
    if args.install_timm and pythonpath is None:
        # A scratch-local timm install is useless unless it is importable.
        pythonpath = validate_pythonpath(scratch + "/pylibs")

    score_out = remote_path(f"{scratch}/out/{cls}/scores.json")
    score_audit = remote_path(f"{scratch}/out/{cls}/scores_audit.json")
    dataset_folders = (sorted(p for p in dataset.iterdir() if p.is_dir())
                       if dataset.is_dir() else [])
    for folder in dataset_folders:
        validate_class(folder.name)  # folder names enter remote shell paths
    directories = [
        remote_path(f"{scratch}/scripts/model_comparison"),
        remote_path(f"{scratch}/dataset"),
        remote_path(f"{scratch}/frozen"),
        remote_path(f"{scratch}/out/{cls}"),
        remote_path(f"{scratch}/decision"),
    ]
    directories.extend(remote_path(f"{scratch}/dataset/{folder.name}")
                       for folder in dataset_folders)
    steps: list[dict] = [
        ("ssh", [HOST, "mkdir", "-p", *directories]),
        ("scp", ["-r", f"{scripts}{posixpath.sep}.",
                 f"{HOST}:{remote_path(scratch + '/scripts/model_comparison')}/"]),
    ]
    if args.reuse_scratch:
        # A prior attempt staged the dataset; retire any watchdog it left
        # armed, then reuse the data instead of re-sending ~0.7 GB. The bracket
        # escape matches the real watchdog process but not the shell running
        # this command, which would otherwise kill its own ssh session.
        steps.append(("ssh", [HOST, "pkill", "-f",
                              f"'{remote_path(scratch + '/[w]atchdog.py')}'",
                              "||", "true"]))
    elif getattr(args, "archive", None):
        # One stream instead of ~20k SFTP file round trips.
        archive_remote = remote_path(scratch + "/dataset_bundle.tar")
        steps.append(("scp", [str(Path(args.archive).resolve()), f"{HOST}:{archive_remote}"]))
        steps.append(("ssh", [HOST, "tar", "-xf", archive_remote, "-C", scratch]))
    else:
        for folder in dataset_folders:
            steps.append(("scp", ["-r", f"{folder}{posixpath.sep}.",
                                  f"{HOST}:{remote_path(scratch + '/dataset/' + folder.name)}/"]))
        steps.append(("scp", ["-r", f"{frozen}{posixpath.sep}.",
                              f"{HOST}:{remote_path(scratch + '/frozen')}/"]))
    steps.append(("scp", [str(Path(args.decision).resolve()),
                          f"{HOST}:{remote_path(scratch + '/decision/launch_decision.json')}"]))
    for name in ("go_ahead_request.json", "owner_go_ahead.json"):
        candidate = decision_dir / name
        if candidate.is_file():
            steps.append(("scp", [str(candidate),
                                  f"{HOST}:{remote_path(scratch + '/decision/' + name)}"]))

    if args.install_timm:
        # Install into the dedicated scratch folder only, with --no-deps so the
        # venv's CUDA torch/torchvision are never replaced by a CPU wheel.
        steps.append(("ssh", [HOST, python, "-m", "pip", "install", "--no-deps",
                              "--target", remote_path(scratch + "/pylibs"), "timm"]))

    # A host-side watchdog outlives this driver: if the driver dies, loses its
    # connection or overruns the deadline, it kills the run's processes and
    # cleans the scratch folder, releasing GPU 0 without supervision.
    # The host watchdog accepts exactly 32 lowercase hex characters.
    token = hashlib.sha256(
        f"{decision['announcement_id']}|{cls}|{time.time_ns()}".encode()).hexdigest()[:32]
    deadline = int(time.time()) + max(1, int(args.watchdog_hours * 3600))
    watchdog = remote_path(scratch + "/watchdog.py")
    steps.append(("scp", [str((scripts / "remote_watchdog.py").resolve()),
                          f"{HOST}:{watchdog}"]))
    steps.append(("ssh", [HOST, "touch", remote_path(f"{scratch}/{token}")]))
    steps.append(("ssh", [HOST, "nohup", python, watchdog,
                          "--scratch", scratch, "--token", token,
                          "--deadline", str(deadline), "--class", cls,
                          ">", remote_path(scratch + "/watchdog.log"), "2>&1",
                          "<", "/dev/null", "&"]))

    common = [HOST, "env", f"CUDA_VISIBLE_DEVICES={gpu}"]
    if pythonpath:
        common.append(f"PYTHONPATH={pythonpath}")
    common.append(python)
    steps.append(("ssh", common + [
        remote_path(f"{scratch}/scripts/model_comparison/score_real.py"),
        "--class", cls,
        "--dataset-root", remote_path(f"{scratch}/dataset"),
        "--frozen-dir", remote_path(f"{scratch}/frozen"),
        "--out", score_out,
        "--audit-out", score_audit,
        "--extractor", "real",
        "--device", f"cuda:{gpu}",
        "--decision", remote_path(f"{scratch}/decision/launch_decision.json"),
    ]))
    steps.append(("ssh", common + [
        remote_path(f"{scratch}/scripts/model_comparison/run_benchmark.py"),
        "--class", cls,
        "--dataset-root", remote_path(f"{scratch}/dataset"),
        "--frozen-dir", remote_path(f"{scratch}/frozen"),
        "--out-dir", remote_path(f"{scratch}/out"),
        "--backend", "real",
        "--launch-decision", remote_path(f"{scratch}/decision/launch_decision.json"),
        "--scores-file", score_out,
    ]))
    for name in ("results.json", "progress.json", "scores.json", "scores_audit.json"):
        steps.append(("scp", [
            f"{HOST}:{remote_path(f'{scratch}/out/{cls}/{name}')}",
            str(local_class / name),
        ]))
    steps.append(("ssh", [HOST, "rm", "-rf",
                          remote_path(scratch + "/*"),
                          remote_path(scratch + "/.[!.]*"),
                          remote_path(scratch + "/..?*")]))
    return [{"tool": tool, "argv": argv, "command": " ".join([tool, *argv])}
            for tool, argv in steps]


TRANSIENT = ("connection timed out", "banner exchange", "connection refused",
             "connection reset", "connection closed", "unexpected eof")
SCP_STEP_TIMEOUT_S = 300


def step_timeout(args, step: dict) -> int:
    """Bound short transfers; scoring ssh steps keep the full deadline.

    OpenSSH has no transfer deadline: an SFTP session that stalls mid-copy can
    hang indefinitely even with keepalives. Transfers here are small files, so
    a bounded wait lets the retry loop recover from a dead session.
    """
    limit = int(args.timeout)
    return min(limit, SCP_STEP_TIMEOUT_S) if step["tool"] == "scp" else limit


def is_transient(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in TRANSIENT)


def execute_plan(args, plan: list[dict]) -> None:
    for step in plan:
        binary = args.ssh_bin if step["tool"] == "ssh" else args.scp_bin
        # The real host link drops on long idle transfers; keepalives and scp
        # compression are only applied to the real binaries (fakes in tests are
        # absolute paths).
        options = []
        if binary in ("ssh", "scp"):
            options = ["-o", "ServerAliveInterval=15",
                       "-o", "ServerAliveCountMax=6"]
            if binary == "scp":
                options.append("-C")
        attempts = max(1, int(args.ssh_retries))
        for attempt in range(1, attempts + 1):
            try:
                proc = subprocess.run(
                    [binary, *options, *step["argv"]], capture_output=True,
                    text=True, timeout=step_timeout(args, step),
                )
            except (OSError, subprocess.SubprocessError) as exc:
                if attempt < attempts:
                    time.sleep(min(60, 5 * 2 ** (attempt - 1)))
                    continue
                raise RemoteError(f"{step['tool']} failed to start: {exc}") from exc
            if proc.returncode == 0:
                break
            if attempt < attempts and is_transient(proc.stderr + proc.stdout):
                time.sleep(min(60, 5 * 2 ** (attempt - 1)))
                continue
            raise RemoteError(
                f"{step['tool']} failed ({proc.returncode}): {step['command']}\n"
                f"{proc.stderr.strip()}")


def teardown(args, plan: list[dict]) -> None:
    """Best-effort cleanup of scratch contents after a failure."""
    cleanup = [step for step in plan if step["tool"] == "ssh"
               and "rm" in step["argv"]]
    for step in cleanup:
        binary = args.ssh_bin
        try:
            subprocess.run([binary, *step["argv"]], capture_output=True,
                           text=True, timeout=args.timeout)
        except (OSError, subprocess.SubprocessError):
            pass


def remote_run(args) -> int:
    try:
        validate_class(args.class_name)
        decision = validate_launch_decision(args.decision, args.class_name)
        scratch = remote_path(decision["scratch_root"])
        if scratch != SCRATCH_ROOT:
            raise RemoteError(
                f"scratch_root {scratch!r} is not the dedicated folder {SCRATCH_ROOT}; refused")
        # A single tar stream avoids tens of thousands of SFTP round trips over
        # this link. Built locally, published into scratch, deleted on teardown.
        if (not args.dry_run and not args.reuse_scratch
                and Path(args.dataset_root).is_dir()
                and Path(args.frozen_dir).is_dir()):
            archive = Path(args.out_dir) / "dataset_bundle.tar"
            with tarfile.open(archive, "w") as bundle:
                bundle.add(Path(args.dataset_root).resolve(), arcname="dataset")
                bundle.add(Path(args.frozen_dir).resolve(), arcname="frozen")
            args.archive = str(archive)
        plan = build_plan(args, decision, scratch)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        atomic_write_json(Path(args.out_dir) / "remote_plan.json", {
            "schema_version": 1,
            "class": args.class_name,
            "host": HOST,
            "scratch_root": scratch,
            "launched": False,
            "remote_contacts": [],
            "planned_contacts": [HOST],
            "remote_commands": [step["command"] for step in plan],
        })
        print(f"[dry-run] {len(plan)} remote calls planned; none executed")
        print(f"wrote {Path(args.out_dir) / 'remote_plan.json'}")
        return 0

    # Scratch cleanup releases the host state on success and on failed attempts
    # that were not asked to preserve it. An interrupt or a killed driver also
    # reaches this path; the host-side watchdog covers the case where this
    # Python process cannot run cleanup at all.
    completed = False

    def cleanup() -> None:
        # A failed attempt with --keep-scratch-on-failure keeps its staged data
        # so the next run can skip the ~0.7 GB copy via --reuse-scratch.
        if completed or not args.keep_scratch_on_failure:
            teardown(args, plan)

    def emergency(signum, frame):
        cleanup()
        raise SystemExit(130)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, emergency)
        except (ValueError, OSError):
            pass
    atexit.register(cleanup)

    try:
        execute_plan(args, plan)
        completed = True
    except RemoteError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        cleanup()
        if getattr(args, "archive", None):
            Path(args.archive).unlink(missing_ok=True)

    updated = dict(decision)
    updated["launched"] = True
    updated["execution_mode"] = "launched"
    updated["remote_contacts"] = [HOST]
    updated["remote_commands"] = [step["command"] for step in plan]
    atomic_write_json(Path(args.decision), updated)
    print(f"launched on {HOST} GPU {decision['gpu_ids'][0]}; results fetched; scratch cleaned")
    print(f"wrote {Path(args.decision)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class", dest="class_name", required=True)
    parser.add_argument("--decision", required=True, type=Path)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--frozen-dir", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--scripts-dir", default=None, type=Path)
    parser.add_argument("--ssh-bin", default="ssh")
    parser.add_argument("--scp-bin", default="scp")
    parser.add_argument("--python", default="python",
                        help="reviewed host interpreter (CUDA torch needs a venv)")
    parser.add_argument("--pythonpath", default=None,
                        help="extra import path; must be inside the dedicated scratch folder")
    parser.add_argument("--install-timm", action="store_true",
                        help="install timm into the scratch pylibs folder before scoring")
    parser.add_argument("--watchdog-hours", type=float, default=8.0,
                        help="host-side self-release deadline if this driver dies")
    parser.add_argument("--ssh-retries", type=int, default=3,
                        help="retries for transient SSH/scp connection failures")
    parser.add_argument("--archive", default=None,
                        help=argparse.SUPPRESS)  # prepared internally for real runs
    parser.add_argument("--keep-scratch-on-failure", action="store_true",
                        help="preserve staged data after a failed attempt for reuse")
    parser.add_argument("--reuse-scratch", action="store_true",
                        help="skip dataset staging; reuse a preserved scratch folder")
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return remote_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
