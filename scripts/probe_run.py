#!/usr/bin/env python3
"""Minimal inner command for runner-safety demos (ticket 02).

Writes one jsonl row per (crop_id, arm) into an append-only log and resumes from
the rows already there — the same contract a real run uses. It never opens a
dataset, never sends a request and never touches the model: it exists only to
exercise the lock, the resume bookkeeping and the wrapper's GPU-release paths.

Row shape is the run-log minimum: {"crop_id", "arm", "reply", "ts"}.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_safety import completed_pairs, read_log  # noqa: E402


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--log", type=Path, required=True)
    ap.add_argument("--rows", type=int, default=6, help="stub crop count")
    ap.add_argument("--arms", default="A", help="comma-separated arms, e.g. A,B")
    ap.add_argument("--delay", type=float, default=0.3, help="seconds per row")
    ap.add_argument("--sleep", type=float, default=0.0, help="idle this long before work")
    ap.add_argument("--fail", action="store_true", help="exit 3 after the rows are written")
    args = ap.parse_args(argv)

    if args.sleep:
        print(f"probe: sleeping {args.sleep}s before any work", flush=True)
        try:
            time.sleep(args.sleep)
        except KeyboardInterrupt:
            print("probe: interrupted while idle", flush=True)
            return 130

    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    plan = [(f"probe-{i:03d}", arm) for i in range(1, args.rows + 1) for arm in arms]
    done, _, duplicates = completed_pairs(read_log(args.log))
    todo = [pair for pair in plan if pair not in done]

    print(f"RESUME log={args.log} planned={len(plan)} already={len(plan) - len(todo)} "
          f"todo={len(todo)} duplicates_in_log={len(duplicates)}", flush=True)

    args.log.parent.mkdir(parents=True, exist_ok=True)
    appended = 0
    with open(args.log, "a", encoding="utf-8") as f:
        for crop_id, arm in todo:
            time.sleep(args.delay)
            f.write(json.dumps({"crop_id": crop_id, "arm": arm,
                                "reply": f"stub-{appended + 1}", "ts": now()}) + "\n")
            f.flush()
            appended += 1
            print(f"SENT(crop_id={crop_id}, arm={arm})", flush=True)

    print(f"DONE appended={appended} completed={len(done & set(plan)) + appended} "
          f"of {len(plan)}", flush=True)
    if args.fail:
        print("SIMULATED FAILURE after writing rows", file=sys.stderr, flush=True)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
