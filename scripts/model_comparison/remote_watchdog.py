#!/usr/bin/env python3
"""Ticket #18 — remote, supervisor-independent GPU release.

This runs on the GPU host, inside the dedicated scratch folder, after the local
driver has copied the scripts. If the driver is killed, loses its connection or
exceeds the run deadline, the watchdog terminates the run's python processes and
deletes the scratch contents. GPU 0 is therefore released without any local
supervisor. It stops early when the results file appears (normal completion) or
when its token is removed (the driver disarmed it during teardown).

Only paths under /home/miraz/muja/comparison are ever touched. Exit 2 on an
out-of-bound argument; no remote host is contacted from elsewhere.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import sys
import time
from pathlib import Path

SCRATCH_ROOT = Path("/home/miraz/muja/comparison")
SAFE_TOKEN = re.compile(r"^[0-9a-f]{32}$")
POLL_SECONDS = 15
TERM_GRACE_SECONDS = 5


def bounded(path: str) -> Path:
    resolved = Path(os.path.normpath(path))
    if resolved != SCRATCH_ROOT and SCRATCH_ROOT not in resolved.parents:
        raise ValueError(f"path {path!r} is outside the dedicated scratch folder")
    return resolved


def run_pids(pattern: str) -> list[int]:
    """Only processes whose command line names the scratch scripts directory."""
    proc = Path("/proc")
    if not proc.is_dir():
        return []
    found = []
    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            command = (entry / "cmdline").read_bytes().decode("utf-8", "ignore")
        except OSError:
            continue
        if pattern in command:
            found.append(int(entry.name))
    return found


def release(scratch: Path, reason: str, pattern: str) -> dict:
    victims = run_pids(pattern)
    for pid in victims:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if victims:
        time.sleep(TERM_GRACE_SECONDS)
        for pid in run_pids(pattern):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    for child in sorted(scratch.iterdir()):
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)
    marker = scratch / "gpu_release.json"
    import json
    marker.write_text(json.dumps({
        "status": "released", "reason": reason, "terminated_pids": victims,
        "scratch_root": str(scratch),
    }, sort_keys=True) + "\n", encoding="utf-8")
    return {"released": True, "terminated_pids": victims}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", default=str(SCRATCH_ROOT))
    parser.add_argument("--token", required=True)
    parser.add_argument("--deadline", type=int, required=True)
    parser.add_argument("--class", dest="class_name", required=True)
    parser.add_argument("--release-now", action="store_true",
                        help="immediate release; for a supervised test only")
    args = parser.parse_args(argv)
    if not SAFE_TOKEN.fullmatch(args.token):
        print("error: token must be 32 lowercase hex characters", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[a-z0-9_]+", args.class_name):
        print("error: class must be a plain lowercase identifier", file=sys.stderr)
        return 2
    try:
        scratch = bounded(args.scratch)
        token_path = scratch / args.token
        results = scratch / "out" / args.class_name / "results.json"
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    pattern = str(scratch / "scripts" / "model_comparison")
    if args.release_now:
        release(scratch, "supervised test", pattern)
        print("released")
        return 0
    while time.time() < args.deadline:
        if results.is_file() or not token_path.is_file():
            return 0
        time.sleep(POLL_SECONDS)
    outcome = release(scratch, "deadline exceeded or driver lost", pattern)
    print(f"released gpu; terminated {outcome['terminated_pids']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
