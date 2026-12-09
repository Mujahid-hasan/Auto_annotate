#!/usr/bin/env python3
"""Verify the benchmark lock against the files on disk.

``check(lock_path, base_dir)`` is a pure function returning a list of problems.
The CLI (and ``verify_benchmark``) prints them and exits 1 if any remain; every
run and every score calls this first.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from lock_benchmark import (
    DEFAULT_BASE,
    DEFAULT_OUT,
    IOU_THRESHOLD,
    LOCKED_FILES,
    sha256_of,
)
from split_pilot_sealed import DEFAULT_SEED, split_from_manifest


def check(lock_path: str | Path, base_dir: str | Path) -> list[str]:
    """Return human-readable problems; empty list means the lock is valid."""
    problems: list[str] = []
    try:
        lock = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"cannot read lock file {lock_path}: {exc}"]
    if not isinstance(lock, dict):
        return [f"lock: expected a JSON object, got {type(lock).__name__}"]

    if lock.get("schema") != 1:
        problems.append(f"schema: expected 1, got {lock.get('schema')!r}")
    if lock.get("iou_threshold") != IOU_THRESHOLD:
        problems.append(f"iou_threshold: expected {IOU_THRESHOLD}, "
                        f"got {lock.get('iou_threshold')!r}")

    files = lock.get("files", {})
    if not isinstance(files, dict):
        problems.append(f"files: expected an object, got {type(files).__name__}")
    else:
        for name in LOCKED_FILES:
            entry = files.get(name)
            if not isinstance(entry, dict):
                problems.append(f"{name}: missing from lock")
                continue
            path = Path(base_dir) / name
            if not path.is_file():
                problems.append(f"{name}: missing on disk")
                continue
            actual = sha256_of(path)
            if actual["sha256"] != entry.get("sha256"):
                problems.append(f"{name}: sha256 mismatch")
            if actual["bytes"] != entry.get("bytes"):
                problems.append(f"{name}: byte-size mismatch")

    split = lock.get("split", {})
    if not isinstance(split, dict):
        problems.append(f"split: expected an object, got {type(split).__name__}")
        split = None

    if isinstance(split, dict):
        seed = split.get("seed", DEFAULT_SEED)
    else:
        seed = DEFAULT_SEED
    try:
        pilot, sealed = split_from_manifest(
            Path(base_dir) / "gold_manifest.json", seed=seed)
    except (OSError, ValueError, KeyError) as exc:
        problems.append(f"gold_manifest.json: cannot recompute split: {exc}")
        pilot = sealed = None  # type: ignore[assignment]

    if pilot is not None and isinstance(split, dict):
        locked_pilot, locked_sealed = split.get("pilot", []), split.get("sealed", [])
        if sorted(locked_pilot) != pilot:
            problems.append("split.pilot: does not match recomputed split")
        if sorted(locked_sealed) != sealed:
            problems.append("split.sealed: does not match recomputed split")
        if set(locked_pilot) & set(locked_sealed):
            problems.append("split: pilot and sealed are not disjoint")
        if len(locked_pilot) + len(locked_sealed) != 30:
            problems.append("split: pilot + sealed is not 30 frames")

    return problems


def verify_benchmark(lock_path: str | Path, base_dir: str | Path) -> int:
    """Print every problem and raise SystemExit(1) if any; else return 0."""
    problems = check(lock_path, base_dir)
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}")
        print(f"benchmark verification FAILED ({len(problems)} problem(s))")
        raise SystemExit(1)
    print("benchmark verification OK")
    return 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("lock", nargs="?", default=str(DEFAULT_OUT))
    ap.add_argument("gold_dir", nargs="?", default=str(DEFAULT_BASE))
    args = ap.parse_args(argv)
    verify_benchmark(args.lock, args.gold_dir)


if __name__ == "__main__":
    main()
