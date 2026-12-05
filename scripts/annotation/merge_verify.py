#!/usr/bin/env python3
"""Merge per-class verification JSONLs into one accepted set.

Step B verifies every drawn box against each class's feature config, so the
same (image basename, box) appears in several files with different verdicts.
The scorer reads one verdict per box; this utility resolves the conflict with
OR semantics: a box is accepted when ANY class config accepts it. Error rows
are rejections and never create an acceptance.

The output is deterministic (sorted by key, with a canonical tiebreak), so the
result does not depend on the order the per-class files were passed in.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def read_jsonl(path: str | Path) -> list[dict]:
    return [json.loads(line) for line in
            Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def key_of(row: dict) -> tuple[str, tuple]:
    """Same key the scorer uses: basename image plus the raw box."""
    return (row["image"].rsplit("/", 1)[-1], tuple(row["box"]))


def sort_key(item: tuple[tuple, dict, str]) -> tuple:
    """Canonical order that does not depend on input-file order."""
    key, row, source = item
    return (key[0], key[1], str(row.get("discriminators_sha256", "")),
            json.dumps(row, sort_keys=True), source)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs", nargs="+", required=True,
                    help="per-class verify JSONLs (all labels, one per config)")
    ap.add_argument("--out", required=True, help="merged verify JSONL")
    args = ap.parse_args(argv)

    items = []
    for path in args.inputs:
        source = os.path.basename(path)
        for row in read_jsonl(path):
            items.append((key_of(row), row, source))
    items.sort(key=sort_key)

    groups: dict[tuple, list[tuple[tuple, dict, str]]] = {}
    for item in items:
        groups.setdefault(item[0], []).append(item)

    merged = []
    for key in sorted(groups):
        group = groups[key]
        accepted = [it for it in group if it[1].get("verdict") is True]
        chosen = accepted[0] if accepted else group[0]
        rec = dict(chosen[1])
        rec["verdict"] = bool(accepted)
        rec["merge_sources"] = sorted({it[2] for it in group})
        merged.append(rec)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in merged),
        encoding="utf-8")
    print("merged %d boxes from %d files -> %s"
          % (len(merged), len(args.inputs), out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
