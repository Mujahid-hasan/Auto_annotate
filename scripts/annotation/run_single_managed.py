#!/usr/bin/env python3
"""``run_single.py`` under a managed GPU-service lifecycle.

Same pipeline and same arguments as ``run_single.py``, plus the services it
needs are started first and stopped afterwards (see
``service_lifecycle.py`` for the rules). ``lifecycle.json`` lands in the run
directory next to ``stages.json`` / ``overlay.png``.

Usage::

    python scripts/annotation/run_single_managed.py --image picture.jpg \\
        --arm configs/experiments/a4_find_all_merge.json \\
        --out reports/single/managed_try1

When there is no ``--out`` the run directory is ``reports/single/<UTC
stamp>``, the same default as ``run_single.py``.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from run_single import DEFAULT_ARM, DEFAULT_OUT_ROOT, run_single
from service_lifecycle import LifecycleConfig, run_managed


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--image", required=True,
        help="any image on disk; no gold labels are needed")
    parser.add_argument(
        "--arm", default=str(DEFAULT_ARM),
        help="arm config JSON file (default: %(default)s)")
    parser.add_argument(
        "--out",
        help="output directory (default: reports/single/<UTC stamp>)")
    parser.add_argument(
        "--variant",
        help="pre-declared threshold variant of the arm config to apply")
    parser.add_argument(
        "--detector-url", default="http://192.168.55.23:8092",
        help="YOLO11l detector base URL (default: %(default)s)")
    parser.add_argument(
        "--sam3-url", default="http://192.168.55.23:8091",
        help="SAM3 base URL (default: %(default)s)")
    parser.add_argument(
        "--gpu-agent", default=None,
        help="the read-only GPU agent's /status URL")
    parser.add_argument(
        "--ssh-host", default=None,
        help="the GPU box SSH target (user@host)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    image = Path(args.image)
    arm = Path(args.arm)
    # The cheap local checks run before the lifecycle touches the GPU box: a
    # bad path must never start services.
    if not image.is_file():
        print(f"run_single: image: not a file: {image}", file=sys.stderr)
        return 2
    if not arm.is_file():
        print(f"run_single: arm: not a file: {arm}", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else DEFAULT_OUT_ROOT / _stamp()
    if out.exists():
        print(f"run_single: out: {out} already exists; a single-image run "
              "never overwrites an earlier one", file=sys.stderr)
        return 2
    config = LifecycleConfig()
    if args.gpu_agent:
        config.gpu_agent_url = args.gpu_agent
    if args.ssh_host:
        config.ssh_host = args.ssh_host

    captured = {}

    def pipeline():
        result = run_single(
            args.image, arm_path=args.arm, out=out, variant=args.variant,
            detector_url=args.detector_url, sam3_url=args.sam3_url)
        captured["result"] = result
        return result

    managed = run_managed(pipeline, out_dir=out, config=config,
                          image_name=Path(args.image).name)

    result = captured.get("result")
    if result is not None:
        print(f"single run {result.out_dir}: {result.status} "
              f"({result.stages_done}/{result.stages_total} stages, "
              f"{result.final_boxes} final boxes)")
        if result.error is not None:
            error = result.error
            where = f"stage {error['stage']!r}: " if error["stage"] else ""
            print(f"run_single: {where}{error['message']}", file=sys.stderr)
            if error["hint"]:
                print(f"run_single: hint: {error['hint']}", file=sys.stderr)
    else:
        record = managed.record
        if record["pipeline"]["error"]:
            print(f"run_single: {record['pipeline']['error']}",
                  file=sys.stderr)
        if record["error"]:
            print(f"run_single: managed: {record['error']['message']}",
                  file=sys.stderr)
    return managed.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
