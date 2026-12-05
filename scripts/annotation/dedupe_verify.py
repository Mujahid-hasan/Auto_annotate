#!/usr/bin/env python3
"""Collapse lossless duplicate verification rows by (image basename, box).

The tiled proposer can emit the same drawn box twice with different claimed
labels, so verify.py writes one row per proposal occurrence. Those extra rows
repeat a verdict the merged set already has, but break the one-row-per-key
integrity invariant. Keep the first row per key and quarantine the rest. A
duplicate group whose verdict or status disagrees is a real conflict: fail
closed instead of silently choosing one.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def key_of(row: dict) -> tuple[str, tuple]:
    """Same key the scorer and integrity check use: basename plus raw box."""
    return (row["image"].rsplit("/", 1)[-1], tuple(row["box"]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="per-class verify JSONL")
    ap.add_argument("--out", required=True, help="deduplicated JSONL")
    ap.add_argument("--quarantine", required=True,
                    help="the dropped duplicate rows, for audit")
    args = ap.parse_args(argv)

    rows = [json.loads(line) for line in
            Path(args.input).read_text(encoding="utf-8").splitlines()
            if line.strip()]

    kept: list[dict] = []
    dropped: list[dict] = []
    first_by_key: dict[tuple, dict] = {}
    for row in rows:
        key = key_of(row)
        first = first_by_key.get(key)
        if first is None:
            first_by_key[key] = row
            kept.append(row)
            continue
        if (first.get("verdict") != row.get("verdict")
                or first.get("status") != row.get("status")):
            print("CONFLICT for duplicate key %r: verdict/status disagree"
                  % (key,), file=sys.stderr)
            return 2
        dropped.append(row)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in kept),
                   encoding="utf-8")
    q = Path(args.quarantine)
    q.parent.mkdir(parents=True, exist_ok=True)
    q.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in dropped),
                 encoding="utf-8")
    print("kept=%d dropped=%d -> %s" % (len(kept), len(dropped), out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
