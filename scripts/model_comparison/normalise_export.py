#!/usr/bin/env python3
"""Ticket #18: local normalisation of flat single-class exports.

The downloaded excavator export (and its sibling class exports) use a flat
layout: ``<export>/classes.txt``, ``<export>/annotations.json`` and
``crops/{good,bad,unjudged}/<class>/*.jpg``. ``build_dataset.py`` expects
``<root>/<class>/{classes.txt,annotations.json,crops/...}`` instead.

This CLI copies each export into a NEW root under its class name, leaving crop
bytes untouched. It never contacts a GPU, a network or a remote host; no class
name, dataset path or negative rule is changed. ``--dry-run`` is a local-only
declaration, not a licence to launch anything.

Exit 2 with a message on stderr on any integrity failure.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

STATUSES = ("good", "bad", "unjudged")


class NormaliseError(Exception):
    """Integrity failure in an export or its arguments."""


def normalise_one(export: Path, cls: str, out_root: Path) -> dict[str, int]:
    """Write one class folder under ``out_root``; return a per-status count."""
    if not export.is_dir():
        raise NormaliseError(f"export is not a directory: {export}")
    classes_txt = export / "classes.txt"
    annotations = export / "annotations.json"
    if not classes_txt.is_file():
        raise NormaliseError(f"missing classes.txt in {export}")
    if not annotations.is_file():
        raise NormaliseError(f"missing annotations.json in {export}")
    names = [line.strip() for line in classes_txt.read_text(encoding="utf-8").splitlines()]
    names = [name for name in names if name]
    if not names or names[0] != cls:
        raise NormaliseError(f"classes.txt in {export} does not name class {cls!r}: {names}")

    target = out_root / cls
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(classes_txt, target / "classes.txt")
    shutil.copyfile(annotations, target / "annotations.json")

    counts: dict[str, int] = {}
    for status in STATUSES:
        source = export / "crops" / status / cls
        destination = target / "crops" / status
        files = sorted(p for p in source.rglob("*") if p.is_file()) if source.is_dir() else []
        if files:
            destination.mkdir(parents=True, exist_ok=True)
            for path in files:
                shutil.copyfile(path, destination / path.name)
        counts[status] = len(files)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class", required=True, help="target class name (folder name is authoritative)")
    parser.add_argument("--export", required=True, type=Path, help="flat export of the target class")
    parser.add_argument("--sibling", action="append", default=[], metavar="CLASS=PATH",
                        help="additional flat export supplying the other-class negative pool")
    parser.add_argument("--out-root", required=True, type=Path, help="NEW root to write class folders into")
    parser.add_argument("--dry-run", action="store_true", help="local artifacts only; no GPU/network/remote writes")
    args = parser.parse_args(argv)
    cls = getattr(args, "class")
    try:
        siblings: list[tuple[str, Path]] = []
        seen = {cls}
        for spec in args.sibling:
            if "=" not in spec:
                raise NormaliseError(f"--sibling must be CLASS=PATH, got {spec!r}")
            name, path = spec.split("=", 1)
            name = name.strip()
            if not name or name in seen:
                raise NormaliseError(f"duplicate or empty sibling class {name!r}")
            seen.add(name)
            siblings.append((name, Path(path)))
        counts = normalise_one(args.export, cls, args.out_root)
        summaries = [f"{cls}=" + ",".join(f"{k}:{v}" for k, v in counts.items())]
        for name, path in siblings:
            sibling_counts = normalise_one(path, name, args.out_root)
            summaries.append(f"{name}=" + ",".join(f"{k}:{v}" for k, v in sibling_counts.items()))
    except (NormaliseError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("crops=" + " ".join(summaries))
    if args.dry_run:
        print("[dry-run] local artifacts only; no GPU, no network, no remote writes")
    print(f"wrote {args.out_root / cls}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
