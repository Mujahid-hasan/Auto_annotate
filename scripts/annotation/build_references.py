#!/usr/bin/env python3
"""Build the three-class reference-set boxes for the scorer.

The scorer pairs proposals against human boxes keyed by class and frame id
(basename). The raw dataset annotations key by full image path and contain many
frames outside this experiment, so this step narrows them to the committed
frame-set manifest. No image is opened and no model or GPU is involved; a human
verdict in `status` is never inferred or changed.

Usage:
    python scripts/annotation/build_references.py \
        --datasets-root Datasets \
        --manifest reports/annotation/three_class_manifest.json \
        --out reports/annotation/three_class_references.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_manifest import CLASSES, load_dataset  # noqa: E402


def build(datasets_root: Path, frames: list[dict]) -> dict:
    """Reference boxes by class and frame id, restricted to the manifest."""
    wanted = {row["image"] for row in frames}
    refs: dict[str, dict] = {}
    for cls in CLASSES:
        try:
            boxes = load_dataset(datasets_root, cls)
        except FileNotFoundError as exc:
            sys.exit("FATAL: reference dataset for %s is missing: %s" % (cls, exc))
        refs[cls] = {frame: boxes[frame] for frame in sorted(wanted)
                     if frame in boxes}
    return refs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--datasets-root", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    refs = build(args.datasets_root, manifest["frames"])
    counts = {cls: sum(len(v) for v in frames.values())
              for cls, frames in refs.items()}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(refs, indent=2) + "\n", encoding="utf-8")
    print("reference frames=%d boxes=%s -> %s"
          % (len({f for c in refs.values() for f in c}), counts, args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
